"""Base entity for the Open Controller integration."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, MANUFACTURER
from .device import OpenControllerDevice


class OpenControllerEntity(Entity):
    """Base class for Open Controller entities."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, device: OpenControllerDevice) -> None:
        """Initialize the entity."""
        self.device = device
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device.address)},
            name=device.name,
            manufacturer=MANUFACTURER,
            model="Bluetooth remote",
        )

    @property
    def available(self) -> bool:
        """Return if the remote is available."""
        return self.device.available

    async def async_added_to_hass(self) -> None:
        """Register for state updates."""
        self.async_on_remove(
            self.device.async_add_state_listener(self._handle_state_update)
        )

    @callback
    def _handle_state_update(self) -> None:
        """Write the latest state."""
        self.async_write_ha_state()
