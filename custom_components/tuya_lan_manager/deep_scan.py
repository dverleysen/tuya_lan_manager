"""Deep scan: find Tuya devices that don't broadcast.

Sweep the local IPv4 subnets for TCP 6668, then try the local keys of devices
that have no working local connection yet against every unclaimed open IP.
"""

from __future__ import annotations

import asyncio
import ipaddress
import time
from typing import TYPE_CHECKING, Any

from homeassistant.components import network
from homeassistant.core import HomeAssistant

from .const import LOCAL_TCP_PORT, LOGGER, SLEEPY_CATEGORIES
from .probe import probe_device

if TYPE_CHECKING:
    from .hub import LocalManagerHub

MIN_PREFIX = 22  # never sweep more than 1024 addresses per adapter
CONNECT_TIMEOUT = 1.5
SWEEP_CONCURRENCY = 128


async def async_local_networks(hass: HomeAssistant) -> list[ipaddress.IPv4Network]:
    nets: list[ipaddress.IPv4Network] = []
    for adapter in await network.async_get_adapters(hass):
        if not adapter.get("enabled"):
            continue
        for ip in adapter.get("ipv4", []):
            net = ipaddress.ip_network(f"{ip['address']}/{max(ip['network_prefix'], MIN_PREFIX)}", strict=False)
            if net.is_private and not net.is_loopback and net not in nets:
                nets.append(net)
    return nets


async def _port_open(ip: str, sem: asyncio.Semaphore, progress: dict[str, Any] | None = None) -> bool:
    try:
        return await _port_open_inner(ip, sem)
    finally:
        if progress is not None:
            progress["done"] += 1


async def _port_open_inner(ip: str, sem: asyncio.Semaphore) -> bool:
    async with sem:
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(ip, LOCAL_TCP_PORT), CONNECT_TIMEOUT)
        except (OSError, asyncio.TimeoutError):
            return False
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
        return True


async def async_sweep(hass: HomeAssistant, progress: dict[str, Any] | None = None) -> list[str]:
    """Return all IPs in the local subnets with TCP 6668 open."""
    own = set()
    hosts: list[str] = []
    for adapter in await network.async_get_adapters(hass):
        for ip in adapter.get("ipv4", []):
            own.add(ip["address"])
    for net in await async_local_networks(hass):
        hosts += [str(h) for h in net.hosts() if str(h) not in own]
    sem = asyncio.Semaphore(SWEEP_CONCURRENCY)
    if progress is not None:
        progress.update(phase="sweep", done=0, total=len(hosts))
    results = await asyncio.gather(*(_port_open(h, sem, progress) for h in hosts))
    return [h for h, ok in zip(hosts, results) if ok]


async def async_deep_scan(hub: LocalManagerHub) -> dict[str, Any]:
    hass = hub.hass
    started = time.monotonic()
    progress = hub.deep_scan_progress
    progress.clear()
    progress.update(phase="sweep", done=0, total=0, open=0, found=0, started=time.time())
    open_ips = await async_sweep(hass, progress)
    progress["open"] = len(open_ips)

    devices = await hub.cloud.async_get_devices()
    working_ips = set()
    candidates = []
    for dev in devices:
        local = hub.store.get(dev["id"])
        probe = local.get("probe") or {}
        if dev["id"] in hub.runtimes and hub.runtimes[dev["id"]].worker:
            working_ips.add(hub.runtimes[dev["id"]].worker.ip)
        elif probe.get("ok"):
            working_ips.add(probe.get("ip") or local.get("manual_ip") or local.get("ip"))
        elif dev["local_key"] and not dev["sub"]:
            candidates.append(dev)

    # Most likely first: cloud-online devices, battery sensors last
    candidates.sort(key=lambda d: (d["category"] in SLEEPY_CATEGORIES, not d["online"]))

    free_ips = [ip for ip in open_ips if ip not in working_ips]
    LOGGER.debug("Deep scan: %s open, %s unclaimed, %s candidates", len(open_ips), len(free_ips), len(candidates))

    claimed: set[str] = set()
    matches: list[dict[str, Any]] = []
    progress.update(phase="match", done=0, total=len(free_ips))

    async def _match_ip(ip: str) -> None:
        for dev in candidates:
            if dev["id"] in claimed:
                continue
            stored_version = hub.store.get(dev["id"]).get("version")
            result = await hass.async_add_executor_job(
                probe_device, dev["id"], ip, dev["local_key"], stored_version
            )
            if result.get("ok") and dev["id"] not in claimed:
                claimed.add(dev["id"])
                hub.store.update(dev["id"], ip=ip, version=result["version"], manual_ip=None, probe=result)
                matches.append({"id": dev["id"], "name": dev["name"], "ip": ip, "version": result["version"]})
                progress["found"] = len(matches)
                return

    # Different IPs in parallel (each device accepts one connection, each IP is one device)
    sem = asyncio.Semaphore(8)

    async def _guarded(ip: str) -> None:
        async with sem:
            try:
                await _match_ip(ip)
            finally:
                progress["done"] += 1

    await asyncio.gather(*(_guarded(ip) for ip in free_ips))

    progress["phase"] = "done"
    unmatched = [ip for ip in free_ips if ip not in {m["ip"] for m in matches}]
    return {
        "networks": [str(n) for n in await async_local_networks(hass)],
        "open": len(open_ips),
        "unclaimed": len(free_ips),
        "candidates": len(candidates),
        "matches": matches,
        "unmatched_ips": unmatched,
        "seconds": int(time.monotonic() - started),
    }
