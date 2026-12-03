"""Config flow for the Open Controller integration."""

from __future__ import annotations

import json
import re
from typing import Any

import voluptuous as vol

from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult

from .const import (
    CONF_ADDRESS,
    CONF_BUTTON_MAP,
    CONF_NAME,
    DEFAULT_NAME,
    DOMAIN,
)

MAC_RE = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")


class OpenControllerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Open Controller."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._discovered: BluetoothServiceInfoBleak | None = None

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> FlowResult:
        """Handle a remote discovered over Bluetooth."""
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._discovered = discovery_info
        self.context["title_placeholders"] = {
            "name": discovery_info.name or discovery_info.address
        }
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Confirm adding a discovered remote."""
        assert self._discovered is not None

        if user_input is not None:
            return self.async_create_entry(
                title=self._discovered.name or self._discovered.address,
                data={
                    CONF_ADDRESS: self._discovered.address,
                    CONF_NAME: self._discovered.name or DEFAULT_NAME,
                },
            )

        return self.async_show_form(
            step_id="confirm",
            description_placeholders={
                "name": self._discovered.name or self._discovered.address
            },
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle manual setup by MAC address."""
        errors: dict[str, str] = {}

        if user_input is not None:
            address = user_input[CONF_ADDRESS].strip().upper()
            name = (user_input.get(CONF_NAME) or DEFAULT_NAME).strip()

            if not MAC_RE.fullmatch(address):
                errors[CONF_ADDRESS] = "invalid_address"
            else:
                await self.async_set_unique_id(address, raise_on_progress=False)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=name or address,
                    data={CONF_ADDRESS: address, CONF_NAME: name},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): str,
                    vol.Optional(CONF_NAME, default=DEFAULT_NAME): str,
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return OpenControllerOptionsFlow()


class OpenControllerOptionsFlow(OptionsFlow):
    """Handle options for Open Controller."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage the button mapping."""
        errors: dict[str, str] = {}

        if user_input is not None:
            raw = user_input.get(CONF_BUTTON_MAP, "").strip()
            try:
                mapping = json.loads(raw) if raw else {}
                if not isinstance(mapping, dict):
                    raise ValueError
                normalized: dict[str, str] = {}
                for key, value in mapping.items():
                    if not isinstance(key, str) or not isinstance(value, str):
                        raise ValueError
                    normalized[key.replace(" ", "").upper()] = value.strip()
            except ValueError:
                errors[CONF_BUTTON_MAP] = "invalid_mapping"
            else:
                return self.async_create_entry(
                    title="", data={CONF_BUTTON_MAP: normalized}
                )

        current = json.dumps(
            self.config_entry.options.get(CONF_BUTTON_MAP, {}),
            indent=2,
            ensure_ascii=False,
        )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {vol.Optional(CONF_BUTTON_MAP, default=current): str}
            ),
            errors=errors,
        )
