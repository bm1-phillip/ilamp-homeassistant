"""Base entity for iLamp."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import UNIQUE_ID_SUFFIX
from .lamp import ILamp


class ILampEntity(Entity):
    """One light of a lamp; both lights share the lamp's device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, lamp: ILamp, key: str) -> None:
        self.lamp = lamp
        self._attr_translation_key = key
        self._attr_unique_id = f"ilamp_{lamp.address}_{UNIQUE_ID_SUFFIX[key]}"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, lamp.address)},
            name=lamp.name,
            manufacturer="iLamp",
            model="Ceiling lamp (i_Lamp protocol)",
        )

    @property
    def available(self) -> bool:
        return self.lamp.connected

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.lamp.add_listener(self.async_write_ha_state))
