"""Tuya LAN Manager: inventory of Tuya devices with everything needed for local control."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from . import websocket_api
from .cloud_source import CloudSourceError
from .const import DOMAIN, PANEL_COMPONENT, PANEL_STATIC_URL, PANEL_URL
from .hub import LocalManagerHub

TuyaLocalConfigEntry = ConfigEntry  # runtime_data: LocalManagerHub

_VERSION = "0.5.3"
PLATFORMS = [Platform.BINARY_SENSOR, Platform.LIGHT, Platform.SENSOR, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: TuyaLocalConfigEntry) -> bool:
    hub = LocalManagerHub(hass, entry)
    await hub.async_start()
    entry.runtime_data = hub
    try:
        await hub.async_setup_local()
    except CloudSourceError as err:
        await hub.async_stop()
        raise ConfigEntryNotReady(str(err)) from err

    domain_data = hass.data.setdefault(DOMAIN, {})
    if not domain_data.get("static_registered"):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(PANEL_STATIC_URL, str(Path(__file__).parent / "frontend"), False)]
        )
        websocket_api.async_register(hass)
        domain_data["static_registered"] = True

    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL,
        webcomponent_name=PANEL_COMPONENT,
        sidebar_title="Tuya LAN Manager",
        sidebar_icon="mdi:lan-connect",
        module_url=f"{PANEL_STATIC_URL}/tuya-lan-manager-panel.js?v={_VERSION}",
        require_admin=True,
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TuyaLocalConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    frontend.async_remove_panel(hass, PANEL_URL)
    await entry.runtime_data.async_stop()
    return unloaded
