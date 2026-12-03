"""Binary sensor platform for Open Controller."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .device import OpenControllerDevice
from .entity import OpenControllerEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the binary sensor platform."""
    device: OpenControllerDevice = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([OpenControllerConnectedBinarySensor(device)])


class OpenControllerConnectedBinarySensor(OpenControllerEntity, BinarySensorEntity):
    """Whether the remote has an active connection."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "connected"

    def __init__(self, device: OpenControllerDevice) -> None:
        """Initialize the sensor."""
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_connected"

    @property
    def available(self) -> bool:
        """Keep this entity available so it can report disconnects."""
        return True

    @property
    def is_on(self) -> bool:
        """Return True when connected."""
        return self.device.connected
