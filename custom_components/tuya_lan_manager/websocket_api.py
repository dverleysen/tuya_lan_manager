"""Websocket commands used by the panel."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .cloud_source import CloudSourceError
from .const import DOMAIN
from .deep_scan import async_deep_scan

try:  # Home Assistant 2026+ ships probatio as voluptuous replacement
    import probatio as vol
except ImportError:  # pragma: no cover
    import voluptuous as vol


def _hub(hass: HomeAssistant):
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise CloudSourceError("Tuya LAN Manager is not set up")
    return entries[0].runtime_data


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_devices)
    websocket_api.async_register_command(hass, ws_scan)
    websocket_api.async_register_command(hass, ws_deep_scan)
    websocket_api.async_register_command(hass, ws_probe)
    websocket_api.async_register_command(hass, ws_set_ip)
    websocket_api.async_register_command(hass, ws_export)
    websocket_api.async_register_command(hass, ws_local_control)
    websocket_api.async_register_command(hass, ws_local_control_many)
    websocket_api.async_register_command(hass, ws_switch_test)
    websocket_api.async_register_command(hass, ws_deep_scan_progress)


def _status(hub) -> dict[str, Any]:
    return {
        "source": hub.cloud.mode,
        "listening_ports": [p for p in (6666, 6667, 7000) if p not in hub.discovery.port_errors],
        "port_errors": {str(k): v for k, v in hub.discovery.port_errors.items()},
        "discovered": len(hub.discovery.found),
    }


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/devices", vol.Optional("refresh", default=False): bool}
)
@websocket_api.async_response
async def ws_devices(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    try:
        hub = _hub(hass)
        devices = await hub.async_devices(refresh=msg["refresh"])
    except CloudSourceError as err:
        connection.send_error(msg["id"], "cloud_error", str(err))
        return
    connection.send_result(msg["id"], {"devices": devices, "status": _status(hub)})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/scan", vol.Optional("seconds", default=12): int}
)
@websocket_api.async_response
async def ws_scan(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Listen a bit longer (devices broadcast every ~5 s) and nudge v3.5 devices."""
    hub = _hub(hass)
    seconds = max(3, min(msg["seconds"], 30))
    for _ in range(seconds // 3):
        await hass.async_add_executor_job(hub.discovery.send_app_broadcast)
        await asyncio.sleep(3)
    connection.send_result(msg["id"], _status(hub))


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/probe", vol.Required("device_id"): str}
)
@websocket_api.async_response
async def ws_probe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    try:
        result = await _hub(hass).async_probe(msg["device_id"])
    except CloudSourceError as err:
        connection.send_error(msg["id"], "cloud_error", str(err))
        return
    connection.send_result(msg["id"], result)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_ip",
        vol.Required("device_id"): str,
        vol.Optional("ip", default=""): str,
    }
)
@callback
def ws_set_ip(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    _hub(hass).set_manual_ip(msg["device_id"], (msg.get("ip") or "").strip() or None)
    connection.send_result(msg["id"], {})


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/export"})
@websocket_api.async_response
async def ws_export(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    try:
        data = await _hub(hass).async_export()
    except CloudSourceError as err:
        connection.send_error(msg["id"], "cloud_error", str(err))
        return
    connection.send_result(msg["id"], data)


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/deep_scan"})
@websocket_api.async_response
async def ws_deep_scan(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Sweep the LAN for TCP 6668 and match unclaimed IPs with local keys."""
    hub = _hub(hass)
    if hub.deep_scan_running:
        connection.send_error(msg["id"], "busy", "A deep scan is already running")
        return
    hub.deep_scan_running = True
    try:
        result = await async_deep_scan(hub)
    except CloudSourceError as err:
        connection.send_error(msg["id"], "cloud_error", str(err))
        return
    finally:
        hub.deep_scan_running = False
    connection.send_result(msg["id"], result)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/local_control",
        vol.Required("device_id"): str,
        vol.Required("enabled"): bool,
    }
)
@websocket_api.async_response
async def ws_local_control(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Switch a device between local control (entity takeover) and cloud."""
    hub = _hub(hass)
    await hub.async_set_local_control(msg["device_id"], msg["enabled"])
    connection.send_result(msg["id"], {})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/switch_test", vol.Required("device_id"): str}
)
@websocket_api.async_response
async def ws_switch_test(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Toggle a device off/on (or on/off) over the LAN only, to prove local control works without the cloud."""
    connection.send_result(msg["id"], await _hub(hass).async_switch_test(msg["device_id"]))


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/deep_scan_progress"})
@callback
def ws_deep_scan_progress(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Progress of a running deep scan, polled by the panel."""
    hub = _hub(hass)
    connection.send_result(msg["id"], {"running": hub.deep_scan_running, **hub.deep_scan_progress})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/local_control_many", vol.Required("device_ids"): [str]}
)
@websocket_api.async_response
async def ws_local_control_many(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Put several devices under local control at once (one reload)."""
    count = await _hub(hass).async_enable_local_many(msg["device_ids"])
    connection.send_result(msg["id"], {"count": count})
