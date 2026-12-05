"""Diagnostic: is the device connected locally?"""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import TuyaLocalEntity
from .entity_map import EntityDesc


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    hub = entry.runtime_data
    entities = []
    for rt in hub.runtimes.values():
        entities.append(TuyaLocalConnection(hub, rt, EntityDesc("binary_sensor", "_connection", None, "Local connection")))
    async_add_entities(entities)


class TuyaLocalConnection(TuyaLocalEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self.rt.connected

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        worker = self.rt.worker
        return {
            **super().extra_state_attributes,
            "last_error": worker.last_error if worker else "no LAN IP known",
        }
