"""Local switches."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import TuyaLocalEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    hub = entry.runtime_data
    async_add_entities(
        TuyaLocalSwitch(hub, rt, desc)
        for rt in hub.runtimes.values()
        for desc in rt.descs
        if desc.platform == "switch"
    )


class TuyaLocalSwitch(TuyaLocalEntity, SwitchEntity):
    def __init__(self, hub, rt, desc) -> None:
        super().__init__(hub, rt, desc)
        if desc.device_class == "outlet":
            self._attr_device_class = SwitchDeviceClass.OUTLET
        elif desc.device_class == "switch":
            self._attr_device_class = SwitchDeviceClass.SWITCH

    @property
    def is_on(self) -> bool | None:
        value = self.raw_value()
        return None if value is None else bool(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.hub.async_send(self.rt, self.desc, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.hub.async_send(self.rt, self.desc, False)
