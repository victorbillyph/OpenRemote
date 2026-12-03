"""Event platform for Open Controller."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .device import OpenControllerDevice
from .entity import OpenControllerEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the event platform."""
    device: OpenControllerDevice = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([OpenControllerButtonEvent(device)])


class OpenControllerButtonEvent(OpenControllerEntity, EventEntity):
    """Button presses reported by the remote."""

    _attr_translation_key = "button"

    def __init__(self, device: OpenControllerDevice) -> None:
        """Initialize the event entity."""
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_button"
        self._attr_event_types = sorted({"raw", *device.button_map.values()})

    async def async_added_to_hass(self) -> None:
        """Register for HID reports."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.device.async_add_report_listener(self._handle_report)
        )

    @callback
    def _handle_report(self, event_type: str, raw: str) -> None:
        """Fire an event for a HID report."""
        self._trigger_event(event_type, {"raw": raw})
        self.async_write_ha_state()
