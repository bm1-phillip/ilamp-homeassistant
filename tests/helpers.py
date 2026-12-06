"""Shared helpers for the iLamp tests."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant

from custom_components.ilamp.const import DOMAIN

from .conftest import ADDRESS


def make_entry(address: str = ADDRESS, title: str = "Deckenlampe", options: dict | None = None) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN, unique_id=address, title=title, data={CONF_ADDRESS: address}, options=options or {}
    )


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def wait_for(condition: Callable[[], bool], timeout: float = 3) -> None:
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.01)
