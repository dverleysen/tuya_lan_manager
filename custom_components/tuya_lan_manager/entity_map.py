"""Which local entities a device gets, and how its DPs map to them.

Each description links a *cloud* DP code (what the core tuya integration uses in
its unique_id ``tuya.<device_id><code>``) to a *local* DP id (from the cloud's
local_strategy mapping), so we can take over the matching cloud entity.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

# Some devices use a different code locally than in the cloud status
CODE_ALIASES = {
    "switch": ("switch_1",),
    "switch_1": ("switch",),
}

LIGHT_CATEGORIES = {"dj", "dd", "fwd", "dc", "xdd", "fsd", "tgq", "tgkg", "tyndj", "gyd"}
OUTLET_CATEGORIES = {"cz", "pc"}

SWITCH_CODES = (
    "switch",
    *(f"switch_{i}" for i in range(1, 9)),
    *(f"switch_usb{i}" for i in range(1, 7)),
    "child_lock",
)

# code -> (name, device_class, unit, state_class)
SENSOR_CODES: dict[str, tuple[str, str, str, str]] = {
    "cur_power": ("Power", "power", "W", "measurement"),
    "cur_current": ("Current", "current", "A", "measurement"),
    "cur_voltage": ("Voltage", "voltage", "V", "measurement"),
    "add_ele": ("Total energy", "energy", "kWh", "total_increasing"),
}


@dataclass
class EntityDesc:
    platform: str  # switch / sensor / binary_sensor
    code: str  # cloud code (used for the cloud unique_id)
    dp_id: str | None  # local DP id
    name: str | None
    device_class: str | None = None
    unit: str | None = None
    state_class: str | None = None
    entity_category: str | None = None
    scale: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return self.code


def _values(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}


def find_dp(device: dict[str, Any], code: str) -> str | None:
    """Local DP id for a cloud code."""
    by_code = {v.get("code"): dp for dp, v in device.get("dps", {}).items()}
    if code in by_code:
        return by_code[code]
    for alias in CODE_ALIASES.get(code, ()):
        if alias in by_code:
            return by_code[alias]
    return None


def _range(device: dict[str, Any], code: str) -> dict[str, Any]:
    src = device.get("functions", {}).get(code) or device.get("status_range", {}).get(code) or {}
    return _values(src.get("values"))


def _light_desc(device: dict[str, Any]) -> EntityDesc | None:
    status = device.get("status", {})
    functions = device.get("functions", {})
    has = lambda code: code in status or code in functions  # noqa: E731
    if not has("switch_led"):
        return None
    dp_switch = find_dp(device, "switch_led")
    if dp_switch is None:
        return None
    extra: dict[str, Any] = {"switch": ("switch_led", dp_switch)}
    if has("work_mode"):
        extra["mode"] = ("work_mode", find_dp(device, "work_mode"))
    for key, codes in (
        ("bright", ("bright_value_v2", "bright_value")),
        ("temp", ("temp_value_v2", "temp_value")),
    ):
        for code in codes:
            if has(code) and find_dp(device, code):
                rng = _range(device, code)
                extra[key] = (code, find_dp(device, code), int(rng.get("min", 0)), int(rng.get("max", 1000)))
                break
    for code in ("colour_data_v2", "colour_data"):
        if has(code) and find_dp(device, code):
            rng = _range(device, code)
            s_max = int(((rng.get("s") or {}).get("max")) or (1000 if code.endswith("v2") else 255))
            extra["colour"] = (code, find_dp(device, code), s_max)
            break
    return EntityDesc("light", "switch_led", dp_switch, None, extra=extra)


def build_descriptions(device: dict[str, Any]) -> list[EntityDesc]:
    """Entities supported locally for this device."""
    if device.get("sub"):
        return []
    if device.get("category") in LIGHT_CATEGORIES:
        light = _light_desc(device)
        return [light] if light else []
    status = device.get("status", {})
    ranges = device.get("status_range", {})
    functions = device.get("functions", {})
    descs: list[EntityDesc] = []

    for code in SWITCH_CODES:
        if code not in status and code not in functions:
            continue
        dp = find_dp(device, code)
        if dp is None:
            continue
        if code == "child_lock":
            descs.append(EntityDesc("switch", code, dp, "Child lock", entity_category="config"))
        else:
            dc = "outlet" if device.get("category") in OUTLET_CATEGORIES else "switch"
            descs.append(EntityDesc("switch", code, dp, "Switch", device_class=dc))

    switches = [d for d in descs if d.platform == "switch" and d.code != "child_lock"]
    if len(switches) > 1:
        for d in switches:
            num = d.code.rsplit("_", 1)[-1]
            d.extra["number"] = num if num.isdigit() else None

    for code, (name, dc, unit, sc) in SENSOR_CODES.items():
        if code not in status:
            continue
        dp = find_dp(device, code)
        if dp is None:
            continue
        info = _values((ranges.get(code) or {}).get("values"))
        scale = int(info.get("scale", 0) or 0)
        extra = {}
        if code == "cur_current" and (info.get("unit") or "mA") == "mA":
            extra["divide"] = 1000
        descs.append(EntityDesc("sensor", code, dp, name, dc, unit, sc, scale=scale, extra=extra))

    return descs


def scaled(desc: EntityDesc, raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = float(raw) / (10**desc.scale)
    except (TypeError, ValueError):
        return None
    if desc.extra.get("divide"):
        value = value / desc.extra["divide"]
    return round(value, 3)
