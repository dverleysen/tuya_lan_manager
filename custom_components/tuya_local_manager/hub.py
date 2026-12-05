"""Runtime object tying cloud source, discovery and the local store together."""

from __future__ import annotations

import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .cloud_source import CloudSource
from .const import SLEEPY_CATEGORIES
from .discovery import TuyaDiscovery
from .probe import probe_device
from .store import LocalDataStore


class LocalManagerHub:
    """Everything the panel needs."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.cloud = CloudSource(hass, entry)
        self.store = LocalDataStore(hass)
        self.discovery = TuyaDiscovery(hass, self._on_discovered)
        self.deep_scan_running = False

    async def async_start(self) -> None:
        await self.store.async_load()
        await self.discovery.async_start()

    async def async_stop(self) -> None:
        self.discovery.async_stop()
        await self.cloud.async_close()

    @callback
    def _on_discovered(self, dev_id: str, record: dict[str, Any]) -> None:
        stored = self.store.get(dev_id)
        if stored.get("ip") != record["ip"] or stored.get("version") != record["version"]:
            self.store.update(dev_id, ip=record["ip"], version=record["version"])
        stored["last_seen"] = record["last_seen"]

    def _effective_ip(self, dev_id: str) -> str | None:
        stored = self.store.get(dev_id)
        return stored.get("manual_ip") or stored.get("ip")

    async def async_devices(self, refresh: bool = False) -> list[dict[str, Any]]:
        devices = await self.cloud.async_get_devices(refresh=refresh)
        now = time.time()
        out = []
        for dev in devices:
            local = dict(self.store.get(dev["id"]))
            seen = self.discovery.found.get(dev["id"])
            last_seen = seen["last_seen"] if seen else local.get("last_seen")
            probe = local.get("probe") or {}
            if probe.get("ok"):
                state = "ok"
            elif probe:
                state = "error"
            elif self._effective_ip(dev["id"]):
                state = "found"
            elif dev["sub"]:
                state = "sub"
            elif dev["category"] in SLEEPY_CATEGORIES:
                state = "sleepy"
            else:
                state = "unknown"
            out.append(
                {
                    **dev,
                    "local": {
                        "ip": self._effective_ip(dev["id"]),
                        "discovered_ip": local.get("ip"),
                        "manual_ip": local.get("manual_ip"),
                        "version": probe.get("version") if probe.get("ok") else local.get("version"),
                        "last_seen_ago": int(now - last_seen) if last_seen else None,
                        "probe": probe,
                        "state": state,
                        "sleepy": dev["category"] in SLEEPY_CATEGORIES,
                    },
                }
            )
        return out

    async def async_probe(self, dev_id: str) -> dict[str, Any]:
        devices = {d["id"]: d for d in await self.cloud.async_get_devices()}
        dev = devices.get(dev_id)
        if dev is None:
            return {"ok": False, "error": "Unknown device"}
        ip = self._effective_ip(dev_id)
        if not ip:
            return {"ok": False, "error": "No LAN IP known yet: run a scan or enter the IP manually"}
        if not dev["local_key"]:
            return {"ok": False, "error": "No local_key available from the cloud"}
        stored = self.store.get(dev_id)
        result = await self.hass.async_add_executor_job(
            probe_device, dev_id, ip, dev["local_key"], stored.get("version")
        )
        self.store.update(dev_id, probe=result)
        return result

    def set_manual_ip(self, dev_id: str, ip: str | None) -> None:
        self.store.update(dev_id, manual_ip=ip or None, probe=None)

    async def async_export(self) -> list[dict[str, Any]]:
        """Export in tinytuya devices.json style (usable for tuya-local / localtuya)."""
        export = []
        for dev in await self.async_devices():
            export.append(
                {
                    "name": dev["name"],
                    "id": dev["id"],
                    "key": dev["local_key"],
                    "ip": dev["local"]["ip"] or "",
                    "version": dev["local"]["version"] or "",
                    "category": dev["category"],
                    "product_id": dev["product_id"],
                    "product_name": dev["product_name"],
                    "sub": dev["sub"],
                    "node_id": dev["node_id"],
                    "mapping": dev["dps"],
                }
            )
        return export
