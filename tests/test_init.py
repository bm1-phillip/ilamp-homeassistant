"""Tests for setup, unload, availability and options."""

from __future__ import annotations

import logging
import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, STATE_OFF, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.ilamp import lamp as lamp_module
from custom_components.ilamp.const import CONF_BLOCK_WHEN_AWAY, DOMAIN

from .conftest import ADDRESS, Radio
from .helpers import make_entry, setup_entry, wait_for

MAIN = "light.deckenlampe_hauptlicht"
COLOR = "light.deckenlampe_farblicht"


def _available(hass: HomeAssistant) -> bool:
    state = hass.states.get(MAIN)
    return state is not None and state.state != STATE_UNAVAILABLE


async def test_setup_and_unload(
    hass: HomeAssistant, radio: Radio, device_registry: dr.DeviceRegistry, entity_registry: er.EntityRegistry
) -> None:
    entry = make_entry()
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.LOADED

    await wait_for(lambda: _available(hass))
    assert hass.states.get(MAIN).state == STATE_OFF
    assert hass.states.get(MAIN).attributes["friendly_name"] == "Deckenlampe Hauptlicht"
    assert hass.states.get(COLOR).attributes["friendly_name"] == "Deckenlampe Farblicht"

    device = device_registry.async_get_device_by_connection((dr.CONNECTION_BLUETOOTH, ADDRESS), entry.entry_id)
    assert device is not None
    assert device.name == "Deckenlampe"
    assert entity_registry.async_get(MAIN).device_id == device.id

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert not radio.clients[-1].is_connected


async def test_unavailable_without_radio_contact(hass: HomeAssistant, radio: Radio) -> None:
    radio.visible = False
    await setup_entry(hass, make_entry())
    assert hass.states.get(MAIN).state == STATE_UNAVAILABLE
    assert hass.states.get(COLOR).state == STATE_UNAVAILABLE

    radio.visible = True
    await wait_for(lambda: _available(hass))


async def test_existing_entities_keep_their_ids(hass: HomeAssistant, radio: Radio, entity_registry: er.EntityRegistry) -> None:
    """Entities that already exist with the same unique ID are taken over with ID, area and name."""
    old = entity_registry.async_get_or_create(
        "light", DOMAIN, f"ilamp_{ADDRESS}_hauptlicht", suggested_object_id="deckenlampe_hauptlicht"
    )
    entity_registry.async_update_entity(old.entity_id, name="Hauptlicht")
    assert old.config_entry_id is None

    entry = make_entry()
    await setup_entry(hass, entry)
    new = entity_registry.async_get(MAIN)
    assert new.id == old.id
    assert new.config_entry_id == entry.entry_id
    assert new.device_id is not None
    assert new.name == "Hauptlicht"


async def test_drop_and_reconnect_logged_once(hass: HomeAssistant, radio: Radio, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger=lamp_module.__name__)
    await setup_entry(hass, make_entry())
    await wait_for(lambda: _available(hass))
    assert "unavailable" not in caplog.text

    radio.visible = False
    radio.clients[-1].drop()
    await wait_for(lambda: not _available(hass))
    await hass.async_block_till_done()
    assert caplog.text.count("Deckenlampe is unavailable") == 1

    radio.visible = True
    await wait_for(lambda: _available(hass))
    assert caplog.text.count("Deckenlampe is available again") == 1
    assert caplog.text.count("Deckenlampe is unavailable") == 1


async def test_heartbeat_failures_reconnect(hass: HomeAssistant, radio: Radio) -> None:
    await setup_entry(hass, make_entry())
    await wait_for(lambda: _available(hass))
    first = radio.clients[-1]
    first.fail_writes = True
    await wait_for(lambda: len(radio.clients) > 1 and radio.clients[-1] is not first and _available(hass))
    assert not first.is_connected


async def test_connect_failure_retries(hass: HomeAssistant, radio: Radio) -> None:
    radio.fail_connect = True
    await setup_entry(hass, make_entry())
    await hass.async_block_till_done()
    assert hass.states.get(MAIN).state == STATE_UNAVAILABLE
    radio.fail_connect = False
    await wait_for(lambda: _available(hass))


async def test_missing_state_report_keeps_unavailable(hass: HomeAssistant, radio: Radio) -> None:
    radio.lamp.answer_reads = False
    await setup_entry(hass, make_entry())
    await wait_for(lambda: len(radio.clients) >= 2)
    assert hass.states.get(MAIN).state == STATE_UNAVAILABLE


async def test_stop_event_disconnects(hass: HomeAssistant, radio: Radio) -> None:
    await setup_entry(hass, make_entry())
    await wait_for(lambda: _available(hass))
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    assert not radio.clients[-1].is_connected


async def test_option_updates_running_lamp(hass: HomeAssistant, radio: Radio) -> None:
    entry = make_entry()
    await setup_entry(hass, entry)
    assert entry.runtime_data.block_when_away is False

    hass.config_entries.async_update_entry(entry, options={CONF_BLOCK_WHEN_AWAY: True})
    await hass.async_block_till_done()
    assert entry.runtime_data.block_when_away is True


async def test_option_read_on_setup(hass: HomeAssistant, radio: Radio) -> None:
    entry = make_entry(options={CONF_BLOCK_WHEN_AWAY: True})
    await setup_entry(hass, entry)
    assert entry.runtime_data.block_when_away is True
