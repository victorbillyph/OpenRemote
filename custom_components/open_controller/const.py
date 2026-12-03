"""Constants for the Open Controller integration."""

from __future__ import annotations

DOMAIN = "open_controller"
NAME = "Open Controller"
MANUFACTURER = "Open Controller"

CONF_ADDRESS = "address"
CONF_NAME = "name"
CONF_BUTTON_MAP = "button_map"

DEFAULT_NAME = "Controle Bluetooth"

# Bluetooth SIG UUIDs
BATTERY_SERVICE_UUID = "0000180f-0000-1000-8000-00805f9b34fb"
BATTERY_LEVEL_CHAR_UUID = "00002a19-0000-1000-8000-00805f9b34fb"
HID_SERVICE_UUID = "00001812-0000-1000-8000-00805f9b34fb"
HID_REPORT_CHAR_UUID = "00002a4d-0000-1000-8000-00805f9b34fb"

# Timing (seconds)
BATTERY_POLL_INTERVAL = 300

# Maps a raw HID report (uppercase hex, no spaces) to a button name.
# Example: {"0400": "power", "0401": "home"}
DEFAULT_BUTTON_MAP: dict[str, str] = {}
