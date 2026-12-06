"""i_Lamp Bluetooth ceiling lamps (white ring + RGB light) for Home Assistant."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant

from .const import CONF_BLOCK_WHEN_AWAY
from .lamp import ILamp

type ILampConfigEntry = ConfigEntry[ILamp]

PLATFORMS = [Platform.LIGHT]


async def async_setup_entry(hass: HomeAssistant, entry: ILampConfigEntry) -> bool:
    """Set up one lamp.

    The lamp is often without power (wall switch), so setup does not wait for
    it: the lights stay unavailable until the connection is up.
    """
    lamp = ILamp(hass, entry.title, entry.data[CONF_ADDRESS])
    lamp.block_when_away = entry.options.get(CONF_BLOCK_WHEN_AWAY, False)
    entry.runtime_data = lamp
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    lamp.start(entry)

    async def stop_lamp(_event: Event) -> None:
        await lamp.stop()

    async def options_updated(_hass: HomeAssistant, updated: ILampConfigEntry) -> None:
        lamp.block_when_away = updated.options.get(CONF_BLOCK_WHEN_AWAY, False)

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stop_lamp))
    entry.async_on_unload(entry.add_update_listener(options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ILampConfigEntry) -> bool:
    """Unload a lamp and close its connection."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await entry.runtime_data.stop()
    return unload_ok
