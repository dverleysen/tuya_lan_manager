"""Diagnostics with secrets redacted."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_TOKEN_INFO, CONF_USER_CODE

TO_REDACT = {"local_key", "key", CONF_TOKEN_INFO, CONF_USER_CODE, "uuid", "cloud_ip"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    hub = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "port_errors": hub.discovery.port_errors,
        "devices": async_redact_data(await hub.async_devices(), TO_REDACT),
    }
