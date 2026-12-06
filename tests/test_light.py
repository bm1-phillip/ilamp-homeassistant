"""Tests for the main light and the colour light."""

from __future__ import annotations

import pytest

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_RGB_COLOR,
    DOMAIN as LIGHT_DOMAIN,
)
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_OFF, SERVICE_TURN_ON, STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.ilamp.const import CONF_BLOCK_WHEN_AWAY, DOMAIN

from .conftest import Radio
from .helpers import make_entry, setup_entry, wait_for

MAIN = "light.deckenlampe_hauptlicht"
COLOR = "light.deckenlampe_farblicht"


@pytest.fixture
async def lamp_ready(hass: HomeAssistant, radio: Radio) -> Radio:
    hass.states.async_set("person.resident", "home")
    await setup_entry(hass, make_entry())
    await wait_for(lambda: hass.states.get(MAIN).state != STATE_UNAVAILABLE)
    return radio


async def _call(hass: HomeAssistant, service: str, entity_id: str, **data: object) -> None:
    await hass.services.async_call(LIGHT_DOMAIN, service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True)


async def test_main_light_on_with_brightness_and_temperature(hass: HomeAssistant, lamp_ready: Radio) -> None:
    lamp = lamp_ready.lamp
    await _call(hass, SERVICE_TURN_ON, MAIN, **{ATTR_BRIGHTNESS: 255, ATTR_COLOR_TEMP_KELVIN: 6500})
    state = hass.states.get(MAIN)
    assert state.state == STATE_ON
    assert lamp.ring_on and lamp.level == 16 and lamp.temp == 255
    assert state.attributes[ATTR_BRIGHTNESS] == 255
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == 6500

    await _call(hass, SERVICE_TURN_OFF, MAIN)
    assert hass.states.get(MAIN).state == STATE_OFF
    assert not lamp.ring_on


async def test_main_light_on_keeps_level(hass: HomeAssistant, lamp_ready: Radio) -> None:
    await _call(hass, SERVICE_TURN_ON, MAIN)
    assert lamp_ready.lamp.ring_on
    assert lamp_ready.lamp.level == 8


async def test_color_light_on_with_colour_and_effect(hass: HomeAssistant, lamp_ready: Radio) -> None:
    lamp = lamp_ready.lamp
    lamp.ring_on = True
    await _call(hass, SERVICE_TURN_ON, COLOR, **{ATTR_RGB_COLOR: (0, 0, 255), ATTR_BRIGHTNESS: 100, ATTR_EFFECT: "candle"})
    state = hass.states.get(COLOR)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_RGB_COLOR] == (0, 0, 255)
    assert state.attributes[ATTR_EFFECT] == "candle"
    assert lamp.brightness == 100
    # the lamp switches the main light off whenever the colour light changes
    assert hass.states.get(MAIN).state == STATE_OFF

    await _call(hass, SERVICE_TURN_OFF, COLOR)
    assert hass.states.get(COLOR).state == STATE_OFF


async def test_turn_on_allowed_when_nobody_home_by_default(hass: HomeAssistant, lamp_ready: Radio) -> None:
    hass.states.async_set("person.resident", "not_home")
    await _call(hass, SERVICE_TURN_ON, MAIN)
    assert lamp_ready.lamp.ring_on


async def test_turn_on_blocked_when_nobody_home(hass: HomeAssistant, lamp_ready: Radio) -> None:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.config_entries.async_update_entry(entry, options={CONF_BLOCK_WHEN_AWAY: True})
    await hass.async_block_till_done()
    hass.states.async_set("person.resident", "not_home")
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, SERVICE_TURN_ON, MAIN)
    assert err.value.translation_key == "nobody_home"
    assert not lamp_ready.lamp.ring_on


@pytest.mark.parametrize(("entity_id", "service", "key"), [
    (MAIN, SERVICE_TURN_ON, "turn_on_not_confirmed"),
    (COLOR, SERVICE_TURN_ON, "turn_on_not_confirmed"),
])
async def test_turn_on_not_confirmed(
    hass: HomeAssistant, lamp_ready: Radio, entity_id: str, service: str, key: str
) -> None:
    lamp_ready.lamp.ignore_power = True
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, service, entity_id)
    assert err.value.translation_key == key


@pytest.mark.parametrize("entity_id", [MAIN, COLOR])
async def test_turn_off_not_confirmed(hass: HomeAssistant, lamp_ready: Radio, entity_id: str) -> None:
    lamp_ready.lamp.ring_on = True
    lamp_ready.lamp.rgb_on = True
    await _call(hass, SERVICE_TURN_ON, MAIN)  # refresh the state from the lamp
    lamp_ready.lamp.rgb_on = True
    lamp_ready.lamp.ignore_power = True
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, SERVICE_TURN_OFF, entity_id)
    assert err.value.translation_key == "turn_off_not_confirmed"


async def test_command_while_unreachable(hass: HomeAssistant, lamp_ready: Radio) -> None:
    lamp_ready.visible = False
    lamp_ready.clients[-1].drop()
    await wait_for(lambda: hass.states.get(MAIN).state == STATE_UNAVAILABLE)
    lamp = hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    with pytest.raises(HomeAssistantError) as err:
        await lamp.command([])
    assert err.value.translation_key == "unreachable"


async def test_command_connection_lost(hass: HomeAssistant, lamp_ready: Radio) -> None:
    lamp_ready.clients[-1].fail_writes = True
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, SERVICE_TURN_OFF, MAIN)
    assert err.value.translation_key == "connection_lost"


async def test_no_state_answer(hass: HomeAssistant, lamp_ready: Radio) -> None:
    lamp_ready.lamp.answer_reads = False
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, SERVICE_TURN_OFF, MAIN)
    assert err.value.translation_key == "no_state"
