"""Swap entity IDs between the cloud tuya entities and our local ones.

Taking over: the cloud entity is renamed to ``<entity_id>_cloud``, disabled and
labelled "Tuya Cloud"; our local entity gets the original entity_id (plus the
user's name/icon/area/aliases) and the label "Tuya Local". Automations,
dashboards and history keep using the same entity_id.
Releasing does the reverse.
"""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, label_registry as lr

from .const import DOMAIN, LOGGER
from .entity_map import EntityDesc

LABEL_LOCAL = "Tuya Local"
LABEL_CLOUD = "Tuya Cloud"


def local_unique_id(dev_id: str, code: str) -> str:
    return f"{DOMAIN}.{dev_id}{code}"


def cloud_unique_id(dev_id: str, code: str) -> str:
    return f"tuya.{dev_id}{code}"


def ensure_labels(hass: HomeAssistant) -> tuple[str, str]:
    reg = lr.async_get(hass)
    ids = []
    for name, icon, color in (
        (LABEL_LOCAL, "mdi:lan-connect", "green"),
        (LABEL_CLOUD, "mdi:cloud-outline", "grey"),
    ):
        label = reg.async_get_label_by_name(name) or reg.async_create(name, icon=icon, color=color)
        ids.append(label.label_id)
    return ids[0], ids[1]


def _free_entity_id(reg: er.EntityRegistry, wanted: str) -> str:
    candidate, i = wanted, 2
    while reg.async_get(candidate) is not None:
        candidate = f"{wanted}_{i}"
        i += 1
    return candidate


def async_take_over(
    hass: HomeAssistant,
    entry: ConfigEntry,
    dev_id: str,
    descs: list[EntityDesc],
    mapping: dict[str, Any],
    device_registry_id: str | None = None,
) -> list[EntityDesc]:
    """Prepare registry entries. Returns the descriptions that should become entities.

    ``mapping`` (stored per device) is updated in place: {code: {...}}.
    """
    reg = er.async_get(hass)
    local_label, cloud_label = ensure_labels(hass)
    result: list[EntityDesc] = []

    for desc in descs:
        uid = local_unique_id(dev_id, desc.code)
        ours = reg.async_get_entity_id(desc.platform, DOMAIN, uid)
        if ours:
            entry_ = reg.async_get(ours)
            if entry_ and local_label not in entry_.labels:
                reg.async_update_entity(ours, labels=set(entry_.labels) | {local_label})
            result.append(desc)
            continue

        cloud_id = reg.async_get_entity_id(desc.platform, "tuya", cloud_unique_id(dev_id, desc.code))
        cloud = reg.async_get(cloud_id) if cloud_id else None
        if cloud is not None and cloud.disabled_by is not None:
            continue  # the user disabled this one; don't resurrect it locally

        if cloud is not None:
            original_id = cloud.entity_id
            renamed = _free_entity_id(reg, f"{original_id}_cloud")
            reg.async_update_entity(
                original_id,
                new_entity_id=renamed,
                disabled_by=er.RegistryEntryDisabler.USER,
                labels=set(cloud.labels) | {cloud_label},
            )
            # the rename above moved X's history to X_cloud: move it straight back
            _move_history(hass, renamed, original_id)
            created = reg.async_get_or_create(
                desc.platform,
                DOMAIN,
                uid,
                config_entry=entry,
                device_id=cloud.device_id,
                suggested_object_id=original_id.split(".", 1)[1],
                original_name=cloud.original_name or desc.name,
            )
            updates: dict[str, Any] = {
                "labels": (set(cloud.labels) - {cloud_label}) | {local_label},
                "name": cloud.name,
                "icon": cloud.icon,
                "area_id": cloud.area_id,
                "aliases": set(cloud.aliases),
            }
            if created.entity_id != original_id:
                updates["new_entity_id"] = original_id
            reg.async_update_entity(created.entity_id, **updates)
            mapping[desc.code] = {
                "entity_id": original_id,
                "cloud_entity_id": renamed,
                "original_name": cloud.original_name,
            }
            desc.name = cloud.original_name or desc.name
            LOGGER.info("Took over %s from the cloud integration (cloud copy: %s)", original_id, renamed)
        else:
            # no cloud counterpart: the entity is created normally when the platform loads
            mapping[desc.code] = {"entity_id": None, "cloud_entity_id": None}
        result.append(desc)
    return result


def _move_history(hass: HomeAssistant, old_entity_id: str, new_entity_id: str) -> None:
    """Queue a recorder rename of history + long-term statistics (old -> new).

    Home Assistant moves history along with every entity_id rename. A takeover
    renames the cloud entity X -> X_cloud, which would carry X's history (and
    Energy dashboard statistics) away to X_cloud. Queuing the reverse move right
    after the rename (the recorder works through its queue in order) keeps the
    history on X, where automations, dashboards and the Energy dashboard look.
    """
    if "recorder" not in hass.config.components:
        return
    from homeassistant.components.recorder.statistics import (  # noqa: PLC0415
        async_update_statistics_metadata,
    )
    from homeassistant.helpers.recorder import get_instance  # noqa: PLC0415

    get_instance(hass).async_update_states_metadata(old_entity_id, new_entity_id=new_entity_id)
    async_update_statistics_metadata(hass, old_entity_id, new_statistic_id=new_entity_id)


def async_remove_labels(hass: HomeAssistant) -> None:
    """Delete the Tuya Local / Tuya Cloud labels (integration removed)."""
    reg = lr.async_get(hass)
    for name in (LABEL_LOCAL, LABEL_CLOUD):
        label = reg.async_get_label_by_name(name)
        if label is not None:
            reg.async_delete(label.label_id)


def async_release(hass: HomeAssistant, dev_id: str, mapping: dict[str, Any]) -> None:
    """Give every entity_id back to the cloud integration."""
    reg = er.async_get(hass)
    _, cloud_label = ensure_labels(hass)
    for code, info in list(mapping.items()):
        for platform in ("switch", "sensor", "binary_sensor", "light", "select"):
            ours = reg.async_get_entity_id(platform, DOMAIN, local_unique_id(dev_id, code))
            if ours:
                reg.async_remove(ours)
        cloud_id = info.get("cloud_entity_id")
        if cloud_id and reg.async_get(cloud_id):
            cloud = reg.async_get(cloud_id)
            target = info["entity_id"]
            if reg.async_get(target) is not None:
                target = _free_entity_id(reg, target)
            # The rename below makes the recorder move X_cloud's history to the
            # target. Park X's full history (cloud + local period) on X_cloud
            # first, so that move carries it back instead of colliding.
            _move_history(hass, info["entity_id"], cloud_id)
            reg.async_update_entity(
                cloud_id,
                new_entity_id=target,
                disabled_by=None,
                labels=set(cloud.labels) - {cloud_label},
            )
            LOGGER.info("Gave %s back to the cloud integration", target)
        mapping.pop(code, None)
    # connection sensor
    conn = reg.async_get_entity_id("binary_sensor", DOMAIN, local_unique_id(dev_id, "_connection"))
    if conn:
        reg.async_remove(conn)
