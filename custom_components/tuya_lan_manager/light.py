"""Local lights (Tuya categories dj/dd/...).

Two generations exist:
- v1 (DP 1-5): brightness/temperature 25..255 / 0..255; colour as hex
  ``rrggbbhhhhssvv`` locally (s,v 0..255) and JSON {"h","s","v"} in the cloud.
- v2 (DP 20-24): brightness/temperature 10..1000 / 0..1000; colour as hex
  ``hhhhssssvvvv`` locally (s,v 0..1000) and JSON in the cloud.
Tuya colour temperature 0 is warm.
"""

from __future__ import annotations

import colorsys
import json
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ATTR_WHITE,
    ColorMode,
    LightEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import TuyaLocalEntity

MIN_KELVIN = 2000
MAX_KELVIN = 6500


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    hub = entry.runtime_data
    async_add_entities(
        TuyaLocalLight(hub, rt, desc) for rt in hub.runtimes.values() for desc in rt.descs if desc.platform == "light"
    )


def _remap(value: float, src_min: float, src_max: float, dst_min: float, dst_max: float) -> float:
    if src_max == src_min:
        return dst_min
    value = min(max(value, src_min), src_max)
    return dst_min + (value - src_min) * (dst_max - dst_min) / (src_max - src_min)


def decode_colour(raw: Any, s_max: int) -> tuple[float, float, float] | None:
    """-> (hue 0-360, saturation 0-1, value 0-1)."""
    if raw is None or raw == "":
        return None
    try:
        if isinstance(raw, dict) or (isinstance(raw, str) and raw.lstrip().startswith("{")):
            data = raw if isinstance(raw, dict) else json.loads(raw)
            return float(data["h"]), float(data["s"]) / s_max, float(data["v"]) / s_max
        raw = str(raw)
        if len(raw) == 14:  # rrggbb hhhh ss vv
            return int(raw[6:10], 16), int(raw[10:12], 16) / 255, int(raw[12:14], 16) / 255
        if len(raw) == 12:  # hhhh ssss vvvv
            return int(raw[0:4], 16), int(raw[4:8], 16) / 1000, int(raw[8:12], 16) / 1000
    except (KeyError, TypeError, ValueError):
        return None
    return None


def encode_colour_local(h: float, s: float, v: float, s_max: int) -> str:
    if s_max <= 255:
        r, g, b = (round(c * 255) for c in colorsys.hsv_to_rgb(h / 360, s, v))
        return f"{r:02x}{g:02x}{b:02x}{round(h):04x}{round(s * 255):02x}{round(v * 255):02x}"
    return f"{round(h):04x}{round(s * 1000):04x}{round(v * 1000):04x}"


def encode_colour_cloud(h: float, s: float, v: float, s_max: int) -> str:
    return json.dumps({"h": round(h), "s": round(s * s_max), "v": round(v * s_max)})


class TuyaLocalLight(TuyaLocalEntity, LightEntity):
    def __init__(self, hub, rt, desc) -> None:
        super().__init__(hub, rt, desc)
        x = desc.extra
        self._bright = x.get("bright")
        self._temp = x.get("temp")
        self._colour = x.get("colour")
        self._mode = x.get("mode")
        modes: set[ColorMode] = set()
        if self._colour:
            modes.add(ColorMode.HS)
            if self._temp:
                modes.add(ColorMode.COLOR_TEMP)
            elif self._bright:
                modes.add(ColorMode.WHITE)
        elif self._temp:
            modes.add(ColorMode.COLOR_TEMP)
        elif self._bright:
            modes.add(ColorMode.BRIGHTNESS)
        else:
            modes.add(ColorMode.ONOFF)
        self._attr_supported_color_modes = modes
        if ColorMode.COLOR_TEMP in modes:
            self._attr_min_color_temp_kelvin = MIN_KELVIN
            self._attr_max_color_temp_kelvin = MAX_KELVIN

    # --- reading -----------------------------------------------------------------------
    def _get(self, code: str, dp: str | None) -> Any:
        """Local value when we have it, else the cloud's."""
        if self.rt.connected and dp and dp in self.rt.dps:
            return self.rt.dps[dp]
        if self._cloud_device is not None:
            value = (getattr(self._cloud_device, "status", None) or {}).get(code)
            if value is not None:
                return value
        return self.rt.dps.get(dp) if dp else None

    def _hsv(self) -> tuple[float, float, float] | None:
        if not self._colour:
            return None
        code, dp, s_max = self._colour
        return decode_colour(self._get(code, dp), s_max)

    @property
    def _in_colour(self) -> bool:
        if not self._colour:
            return False
        if not self._mode:
            return not (self._bright or self._temp)
        return self._get(*self._mode) == "colour"

    @property
    def is_on(self) -> bool | None:
        value = self._get(*self.desc.extra["switch"])
        return None if value is None else bool(value)

    @property
    def color_mode(self) -> ColorMode:
        modes = self._attr_supported_color_modes
        if self._in_colour:
            return ColorMode.HS
        for mode in (ColorMode.COLOR_TEMP, ColorMode.WHITE, ColorMode.BRIGHTNESS):
            if mode in modes:
                return mode
        return next(iter(modes))

    @property
    def brightness(self) -> int | None:
        if self._in_colour:
            hsv = self._hsv()
            return max(1, round(hsv[2] * 255)) if hsv else None
        if not self._bright:
            return None
        code, dp, lo, hi = self._bright
        value = self._get(code, dp)
        if value is None:
            return None
        return max(1, round(_remap(float(value), lo, hi, 0, 255)))

    @property
    def hs_color(self) -> tuple[float, float] | None:
        hsv = self._hsv()
        return (hsv[0], hsv[1] * 100) if hsv else None

    @property
    def color_temp_kelvin(self) -> int | None:
        if not self._temp:
            return None
        code, dp, lo, hi = self._temp
        value = self._get(code, dp)
        if value is None:
            return None
        return round(_remap(float(value), lo, hi, MIN_KELVIN, MAX_KELVIN))

    # --- writing -----------------------------------------------------------------------
    async def async_turn_on(self, **kwargs: Any) -> None:
        sw_code, sw_dp = self.desc.extra["switch"]
        items: list[tuple[str, str | None, Any, Any]] = [(sw_code, sw_dp, True, True)]

        def set_mode(mode: str) -> None:
            if self._mode:
                items.append((self._mode[0], self._mode[1], mode, mode))

        def set_colour(h: float, s: float, v: float) -> None:
            code, dp, s_max = self._colour
            v = max(v, 0.01)
            items.append((code, dp, encode_colour_local(h, s, v, s_max), encode_colour_cloud(h, s, v, s_max)))

        def set_bright(ha_brightness: int) -> None:
            code, dp, lo, hi = self._bright
            value = round(_remap(ha_brightness, 0, 255, lo, hi))
            items.append((code, dp, value, value))

        brightness = kwargs.get(ATTR_BRIGHTNESS)
        if ATTR_WHITE in kwargs and self._bright:
            set_mode("white")
            set_bright(kwargs[ATTR_WHITE])
        elif ATTR_HS_COLOR in kwargs and self._colour:
            h, s = kwargs[ATTR_HS_COLOR]
            current = self._hsv()
            v = brightness / 255 if brightness is not None else (current[2] if current and self._in_colour else 1.0)
            set_mode("colour")
            set_colour(h, s / 100, v)
        elif ATTR_COLOR_TEMP_KELVIN in kwargs and self._temp:
            code, dp, lo, hi = self._temp
            value = round(_remap(kwargs[ATTR_COLOR_TEMP_KELVIN], MIN_KELVIN, MAX_KELVIN, lo, hi))
            set_mode("white")
            items.append((code, dp, value, value))
            if brightness is not None and self._bright:
                set_bright(brightness)
        elif brightness is not None:
            if self._in_colour:
                current = self._hsv() or (0.0, 0.0, 1.0)
                set_colour(current[0], current[1], brightness / 255)
            elif self._bright:
                set_bright(brightness)
        await self.hub.async_send_many(self.rt, items)

    async def async_turn_off(self, **kwargs: Any) -> None:
        code, dp = self.desc.extra["switch"]
        await self.hub.async_send_many(self.rt, [(code, dp, False, False)])
