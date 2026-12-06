"""Config flow for iLamp."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_ADDRESS, CONF_NAME
from homeassistant.core import callback

from .const import CONF_BLOCK_WHEN_AWAY, DOMAIN

ADDRESS_RE = re.compile(r"[0-9A-F]{2}(:[0-9A-F]{2}){5}")


class ILampConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up one lamp by its Bluetooth address."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            address = user_input[CONF_ADDRESS].strip().upper()
            if not ADDRESS_RE.fullmatch(address):
                errors[CONF_ADDRESS] = "invalid_address"
            else:
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()
                if bluetooth.async_ble_device_from_address(self.hass, address, connectable=True) is None:
                    errors["base"] = "not_found"
                else:
                    return self.async_create_entry(title=user_input[CONF_NAME], data={CONF_ADDRESS: address})
        schema = vol.Schema({vol.Required(CONF_NAME): str, vol.Required(CONF_ADDRESS): str})
        return self.async_show_form(
            step_id="user", data_schema=self.add_suggested_values_to_schema(schema, user_input), errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> ILampOptionsFlow:
        return ILampOptionsFlow()


class ILampOptionsFlow(OptionsFlow):
    """Options of one lamp."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        schema = vol.Schema({vol.Required(CONF_BLOCK_WHEN_AWAY, default=False): bool})
        return self.async_show_form(
            step_id="init", data_schema=self.add_suggested_values_to_schema(schema, self.config_entry.options)
        )
