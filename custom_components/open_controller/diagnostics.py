"""Diagnostics support for Open Controller."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .device import OpenControllerDevice


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    device: OpenControllerDevice = hass.data[DOMAIN][entry.entry_id]
    client = device.client

    services: list[dict[str, Any]] = []
    if client is not None and client.is_connected:
        for service in client.services:
            services.append(
                {
                    "uuid": service.uuid,
                    "description": service.description,
                    "characteristics": [
                        {
                            "uuid": characteristic.uuid,
                            "description": characteristic.description,
                            "properties": list(characteristic.properties),
                        }
                        for characteristic in service.characteristics
                    ],
                }
            )

    return {
        "address": device.address,
        "name": device.name,
        "connected": device.connected,
        "available": device.available,
        "battery": device.battery,
        "rssi": device.rssi,
        "last_report": device.last_report,
        "last_seen": device.last_seen.isoformat() if device.last_seen else None,
        "button_map": device.button_map,
        "services": services,
    }
