"""Read Tuya cloud devices (incl. local_key) from the core tuya integration or an own login."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant

from .const import (
    CONF_ENDPOINT,
    CONF_SOURCE,
    CONF_TERMINAL_ID,
    CONF_TOKEN_INFO,
    CONF_TUYA_ENTRY_ID,
    CONF_USER_CODE,
    LOGGER,
    SOURCE_QR,
    TUYA_CLIENT_ID,
)


class CloudSourceError(Exception):
    """Raised when no device list can be obtained."""


def _plain(value: Any) -> Any:
    """Convert SDK objects (SimpleNamespace / dataclass-like) to JSON-able data."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "__dict__"):
        return {k: _plain(v) for k, v in vars(value).items() if not k.startswith("_")}
    return str(value)


def device_to_dict(device: Any) -> dict[str, Any]:
    """Extract the fields we need from a tuya_sharing CustomerDevice."""
    g = lambda name, default=None: getattr(device, name, default)  # noqa: E731

    # local_strategy: {dp_id: {"status_code": code, "config_item": {...}}}
    dps: dict[str, dict[str, Any]] = {}
    for dp_id, strat in (g("local_strategy") or {}).items():
        strat = strat or {}
        item = strat.get("config_item") or {}
        dps[str(dp_id)] = {
            "code": strat.get("status_code"),
            "type": item.get("valueType"),
            "values": item.get("valueDesc"),
        }

    functions = {}
    for code, func in (g("function") or {}).items():
        functions[code] = {"type": getattr(func, "type", None), "values": getattr(func, "values", None)}
    status_range = {}
    for code, rng in (g("status_range") or {}).items():
        status_range[code] = {"type": getattr(rng, "type", None), "values": getattr(rng, "values", None)}

    return {
        "id": g("id"),
        "name": g("name"),
        "local_key": g("local_key") or "",
        "category": g("category"),
        "product_id": g("product_id"),
        "product_name": g("product_name"),
        "online": bool(g("online")),
        "cloud_ip": g("ip"),
        "sub": bool(g("sub")),
        "node_id": g("node_id"),
        "uuid": g("uuid"),
        "support_local": bool(g("support_local")),
        "status": _plain(g("status") or {}),
        "dps": dps,
        "functions": _plain(functions),
        "status_range": _plain(status_range),
    }


class CloudSource:
    """Provides the device list for one config entry of this integration."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._own_manager: Any = None

    @property
    def mode(self) -> str:
        return self.entry.data.get(CONF_SOURCE, "")

    def _tuya_manager(self) -> Any:
        """Return the Manager of the core tuya integration (defensive)."""
        entry_id = self.entry.data.get(CONF_TUYA_ENTRY_ID)
        tuya_entry = self.hass.config_entries.async_get_entry(entry_id) if entry_id else None
        if tuya_entry is None:
            candidates = self.hass.config_entries.async_entries("tuya")
            tuya_entry = candidates[0] if candidates else None
        if tuya_entry is None:
            raise CloudSourceError("No Tuya integration is configured in Home Assistant")
        if tuya_entry.state is not ConfigEntryState.LOADED:
            raise CloudSourceError(f"The Tuya integration is not loaded (state: {tuya_entry.state.value})")
        runtime = getattr(tuya_entry, "runtime_data", None)
        manager = getattr(runtime, "manager", None)
        if manager is None or not hasattr(manager, "device_map"):
            raise CloudSourceError(
                "Could not read the device list from the Tuya integration; "
                "its internals may have changed. Re-add this integration with your own QR login."
            )
        return manager

    def _build_own_manager(self) -> Any:
        """Create a tuya_sharing Manager from our own QR login (runs in executor)."""
        from tuya_sharing import Manager, SharingTokenListener  # noqa: PLC0415

        hass = self.hass
        entry = self.entry

        class _TokenListener(SharingTokenListener):
            def update_token(self, token_info: dict[str, Any]) -> None:
                data = {
                    **entry.data,
                    CONF_TOKEN_INFO: {
                        "t": token_info["t"],
                        "uid": token_info["uid"],
                        "expire_time": token_info["expire_time"],
                        "access_token": token_info["access_token"],
                        "refresh_token": token_info["refresh_token"],
                    },
                }
                hass.loop.call_soon_threadsafe(
                    lambda: hass.config_entries.async_update_entry(entry, data=data)
                )

        manager = Manager(
            TUYA_CLIENT_ID,
            entry.data[CONF_USER_CODE],
            entry.data[CONF_TERMINAL_ID],
            entry.data[CONF_ENDPOINT],
            entry.data[CONF_TOKEN_INFO],
            _TokenListener(),
        )
        manager.update_device_cache()
        return manager

    async def async_get_manager(self, refresh: bool = False) -> Any:
        """Return the tuya_sharing Manager in use."""
        if self.mode == SOURCE_QR:
            if self._own_manager is None:
                try:
                    self._own_manager = await self.hass.async_add_executor_job(self._build_own_manager)
                except Exception as err:  # noqa: BLE001 - SDK raises generic errors
                    raise CloudSourceError(f"Tuya cloud login failed: {err}") from err
            elif refresh:
                await self.hass.async_add_executor_job(self._own_manager.update_device_cache)
            return self._own_manager
        return self._tuya_manager()

    async def async_send_commands(self, dev_id: str, commands: list[dict[str, Any]]) -> None:
        """Cloud fallback for commands."""
        manager = await self.async_get_manager()
        await self.hass.async_add_executor_job(manager.send_commands, dev_id, commands)

    async def async_cloud_device(self, dev_id: str) -> Any:
        try:
            manager = await self.async_get_manager()
        except CloudSourceError:
            return None
        return manager.device_map.get(dev_id)

    async def async_get_devices(self, refresh: bool = False) -> list[dict[str, Any]]:
        """Return all cloud devices as plain dicts."""
        manager = await self.async_get_manager(refresh)
        devices = []
        for device in list(manager.device_map.values()):
            try:
                devices.append(device_to_dict(device))
            except Exception:  # noqa: BLE001
                LOGGER.exception("Could not read Tuya device %s", getattr(device, "id", "?"))
        devices.sort(key=lambda d: (d["name"] or "").lower())
        return devices

    async def async_close(self) -> None:
        if self._own_manager is not None and getattr(self._own_manager, "mq", None) is not None:
            await self.hass.async_add_executor_job(self._own_manager.mq.stop)
