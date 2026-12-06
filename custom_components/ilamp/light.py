"""Light entities: white ring (main light) and RGB light of an i_Lamp."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ILampConfigEntry
from .const import COLOR_LIGHT, DOMAIN, MAIN_LIGHT
from .entity import ILampEntity
from .lamp import MODES, RING_LEVEL_MAX, rgb_color, rgb_mode, rgb_power, ring_level, ring_power, ring_temperature

# The lamp queues commands itself.
PARALLEL_UPDATES = 0

KELVIN_WARM = 2700
KELVIN_COLD = 6500


async def async_setup_entry(
    hass: HomeAssistant, entry: ILampConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    lamp = entry.runtime_data
    async_add_entities([RingLight(lamp, MAIN_LIGHT), RgbLight(lamp, COLOR_LIGHT)])


def _not_confirmed(key: str, name: str) -> HomeAssistantError:
    return HomeAssistantError(translation_domain=DOMAIN, translation_key=key, translation_placeholders={"name": name})


class RingLight(ILampEntity, LightEntity):
    _attr_color_mode = ColorMode.COLOR_TEMP
    _attr_supported_color_modes = {ColorMode.COLOR_TEMP}
    _attr_min_color_temp_kelvin = KELVIN_WARM
    _attr_max_color_temp_kelvin = KELVIN_COLD

    @property
    def is_on(self) -> bool | None:
        return self.lamp.ring.on

    @property
    def brightness(self) -> int | None:
        level = self.lamp.ring.level
        return None if level is None else max(1, round(level * 255 / RING_LEVEL_MAX))

    @property
    def color_temp_kelvin(self) -> int | None:
        temp = self.lamp.ring.temp
        return None if temp is None else round(KELVIN_WARM + temp * (KELVIN_COLD - KELVIN_WARM) / 255)

    async def async_turn_on(self, **kwargs: Any) -> None:
        if ATTR_BRIGHTNESS in kwargs:
            level = round(kwargs[ATTR_BRIGHTNESS] * RING_LEVEL_MAX / 255)
        else:
            level = self.lamp.ring.level or RING_LEVEL_MAX
        frames = []
        if not self.lamp.ring.on:
            # The power command switches the RGB light off; try the level command first.
            await self.lamp.command([ring_level(level)], turns_on=True)
            if not self.lamp.ring.on:
                frames.append(ring_power(True))
        if ATTR_BRIGHTNESS in kwargs:
            frames.append(ring_level(level))
        if ATTR_COLOR_TEMP_KELVIN in kwargs:
            kelvin = kwargs[ATTR_COLOR_TEMP_KELVIN]
            frames.append(ring_temperature(round((kelvin - KELVIN_WARM) * 255 / (KELVIN_COLD - KELVIN_WARM))))
        await self.lamp.command(frames, turns_on=True)
        if not self.lamp.ring.on:
            raise _not_confirmed("turn_on_not_confirmed", self.lamp.name)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.lamp.command([ring_power(False)])
        if self.lamp.ring.on is not False:
            raise _not_confirmed("turn_off_not_confirmed", self.lamp.name)


class RgbLight(ILampEntity, LightEntity):
    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_supported_features = LightEntityFeature.EFFECT
    _attr_effect_list = list(MODES)

    @property
    def is_on(self) -> bool | None:
        return self.lamp.rgb.on

    @property
    def brightness(self) -> int | None:
        return self.lamp.rgb.brightness

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        return self.lamp.rgb.rgb

    @property
    def effect(self) -> str | None:
        mode = self.lamp.rgb.mode
        return next((name for name, value in MODES.items() if value == mode), None)

    async def async_turn_on(self, **kwargs: Any) -> None:
        r, g, b = kwargs.get(ATTR_RGB_COLOR, self.lamp.rgb.rgb or (255, 255, 255))
        brightness = kwargs.get(ATTR_BRIGHTNESS, self.lamp.rgb.brightness or 255)
        frames = []
        if not self.lamp.rgb.on:
            # The power command switches the white ring off; try the colour command first.
            await self.lamp.command([rgb_color(brightness, r, g, b)], turns_on=True)
            if not self.lamp.rgb.on:
                frames.append(rgb_power(True))
        if ATTR_RGB_COLOR in kwargs or ATTR_BRIGHTNESS in kwargs:
            frames.append(rgb_color(brightness, r, g, b))
        if ATTR_EFFECT in kwargs and kwargs[ATTR_EFFECT] in MODES:
            frames.append(rgb_mode(MODES[kwargs[ATTR_EFFECT]]))
        await self.lamp.command(frames, turns_on=True)
        if not self.lamp.rgb.on:
            raise _not_confirmed("turn_on_not_confirmed", self.lamp.name)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.lamp.command([rgb_power(False)])
        if self.lamp.rgb.on is not False:
            raise _not_confirmed("turn_off_not_confirmed", self.lamp.name)
