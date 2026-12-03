"""Sensor platform for Open Controller."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
)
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
    """Set up the sensor platform."""
    device: OpenControllerDevice = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            OpenControllerBatterySensor(device),
            OpenControllerRssiSensor(device),
            OpenControllerLastSeenSensor(device),
        ]
    )


class OpenControllerBatterySensor(OpenControllerEntity, SensorEntity):
    """Battery level of the remote."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "battery"

    def __init__(self, device: OpenControllerDevice) -> None:
        """Initialize the sensor."""
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_battery"

    @property
    def native_value(self) -> int | None:
        """Return the battery level."""
        return self.device.battery


class OpenControllerRssiSensor(OpenControllerEntity, SensorEntity):
    """Signal strength of the remote."""

    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "rssi"

    def __init__(self, device: OpenControllerDevice) -> None:
        """Initialize the sensor."""
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_rssi"

    @property
    def native_value(self) -> int | None:
        """Return the RSSI."""
        return self.device.rssi


class OpenControllerLastSeenSensor(OpenControllerEntity, SensorEntity):
    """When the remote was last seen."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_translation_key = "last_seen"

    def __init__(self, device: OpenControllerDevice) -> None:
        """Initialize the sensor."""
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_last_seen"

    @property
    def native_value(self):
        """Return the last seen timestamp."""
        return self.device.last_seen
