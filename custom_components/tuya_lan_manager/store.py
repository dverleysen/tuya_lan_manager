"""Persistent local data: discovered IPs, protocol versions, probe results."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import STORAGE_KEY, STORAGE_VERSION


class LocalDataStore:
    """Keeps per-device local information across restarts."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.devices: dict[str, dict[str, Any]] = {}
        self.meta: dict[str, Any] = {}  # integration-wide data, e.g. the IDs of labels we created

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.devices = data.get("devices", {})
        self.meta = data.get("meta", {})

    def update_meta(self, **values: Any) -> None:
        self.meta.update(values)
        self._store.async_delay_save(self._data, 5)

    def get(self, device_id: str) -> dict[str, Any]:
        return self.devices.setdefault(device_id, {})

    def update(self, device_id: str, **values: Any) -> None:
        self.get(device_id).update(values)
        self._store.async_delay_save(self._data, 5)

    async def async_save(self) -> None:
        """Write immediately (before a reload, or on unload)."""
        await self._store.async_save(self._data())

    async def async_remove(self) -> None:
        """Delete the storage file (integration removed)."""
        self.devices = {}
        self.meta = {}
        await self._store.async_remove()

    def _data(self) -> dict[str, Any]:
        return {"devices": self.devices, "meta": self.meta}
