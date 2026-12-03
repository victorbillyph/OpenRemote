#!/usr/bin/env python3
"""Bridge an Amazon Fire TV Bluetooth remote to Home Assistant over MQTT.

The remote is a BLE HID-over-GATT device. On Linux, BlueZ's HID plugin claims
the HID service, so a GATT client (bleak) cannot subscribe to the reports.
Instead, this add-on reads the kernel ``/dev/hidrawN`` node created by the
``uhid``/``hid-generic`` stack, decodes the Fire TV report IDs and publishes
MQTT discovery + events to Home Assistant.

Tested report layout (Fire TV Stick 4K and Lite Alexa Voice Remotes):
  0x01 keyboard page  -> payload[0] = HID keyboard usage (d-pad / select)
  0x02 consumer page  -> payload[0:2] = little-endian 16-bit usage
  0xEF vendor page    -> payload[0] = app shortcut code
"""

from __future__ import annotations

import glob
import json
import logging
import os
import re
import select
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import paho.mqtt.client as mqtt

VERSION = "0.1.0"
OPTIONS_PATH = Path("/data/options.json")
STATE_PATH = Path("/data/state.json")

_LOGGER = logging.getLogger("firetv_remote")

# HID keyboard usage page (0x07) -- report 0x01
KEYBOARD = {
    0x4F: "dpad_right",
    0x50: "dpad_left",
    0x51: "dpad_down",
    0x52: "dpad_up",
    0x28: "select",
    0x58: "select",
    0x29: "back",
    0xF1: "back",
}

# Consumer page (0x0C), little-endian 16-bit usage -- report 0x02
CONSUMER = {
    0x0221: "voice",
    0x0223: "home",
    0x0040: "menu",
    0x00E2: "mute",
    0x00E9: "volume_up",
    0x00EA: "volume_down",
    0x00CD: "play_pause",
    0x00B4: "rewind",
    0x00B3: "fast_forward",
    0x008D: "tv",
    0x0030: "power",
    0x0066: "power",
    0x0224: "back",
}

# App shortcut keys -- vendor input report 0xEF, payload[0]
APPS = {
    0xA1: "prime_video",
    0xA2: "netflix",
    0xA3: "disney_plus",
    0xA4: "peacock",
}

EVENT_TYPES = sorted(
    {*KEYBOARD.values(), *CONSUMER.values(), *APPS.values(), "unknown"}
)


# ---------------------------------------------------------------------------
# Options and state
# ---------------------------------------------------------------------------
def load_options() -> dict[str, Any]:
    """Read Supervisor options."""
    try:
        return json.loads(OPTIONS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_saved_mac() -> str | None:
    """Read the last paired remote MAC."""
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8")).get("remote_mac")
    except (OSError, ValueError):
        return None


def save_mac(mac: str) -> None:
    """Persist the paired remote MAC."""
    try:
        STATE_PATH.write_text(
            json.dumps({"remote_mac": mac}), encoding="utf-8"
        )
    except OSError as err:
        _LOGGER.debug("Could not save state: %s", err)


# ---------------------------------------------------------------------------
# BlueZ helpers (host D-Bus via host_dbus: true)
# ---------------------------------------------------------------------------
def run(
    command: list[str], **kwargs: Any
) -> subprocess.CompletedProcess[str] | None:
    """Run a command and never raise."""
    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            **kwargs,
        )
    except (OSError, subprocess.SubprocessError) as err:
        _LOGGER.debug("Command %s failed: %s", command, err)
        return None


def scan_for_remote() -> str | None:
    """Scan for a Fire TV remote in pairing mode."""
    if shutil.which("bluetoothctl") is None:
        _LOGGER.error("bluetoothctl not found in the add-on image")
        return None

    _LOGGER.info(
        "Scanning for a Fire TV remote. Hold Home for ~10 s to enter pairing mode."
    )
    result = run(["bluetoothctl", "--timeout", "30", "scan", "on"])
    if result is None:
        return None

    devices: dict[str, str] = {}
    for line in (result.stdout or "").splitlines():
        match = re.search(r"Device ([0-9A-Fa-f:]{17}) (.+)", line)
        if match:
            devices[match.group(1).upper()] = match.group(2).strip()

    if not devices:
        return None

    _LOGGER.info("Devices found: %s", devices)
    for mac, name in devices.items():
        lowered = name.lower()
        if any(
            token in lowered
            for token in ("amazon", "fire tv", "firetv", "remote")
        ):
            return mac
    for mac, name in devices.items():
        if name.strip().upper() == "AR":
            return mac
    return None


def pair_remote(mac: str) -> bool:
    """Pair, trust and connect a remote non-interactively."""
    _LOGGER.info("Pairing %s", mac)
    script = "\n".join(
        [
            "agent on",
            "default-agent",
            f"pair {mac}",
            f"trust {mac}",
            f"connect {mac}",
            "quit",
        ]
    ) + "\n"
    result = run(["bluetoothctl"], input=script)
    if result is None:
        return False

    output = (result.stdout or "") + (result.stderr or "")
    _LOGGER.info("bluetoothctl output:\n%s", output.strip())
    lowered = output.lower()
    return (
        "pairing successful" in lowered
        or "already paired" in lowered
        or is_connected(mac)
    )


def is_connected(mac: str) -> bool:
    """Return True when BlueZ reports an active connection."""
    result = run(["bluetoothctl", "info", mac])
    if result is None:
        return False
    return "Connected: yes" in (result.stdout or "")


def read_battery(mac: str) -> int | None:
    """Read the battery percentage exposed by BlueZ, if any."""
    result = run(["bluetoothctl", "info", mac])
    if result is None:
        return None
    match = re.search(
        r"Battery Percentage: 0x([0-9A-Fa-f]+)", result.stdout or ""
    )
    if match:
        return int(match.group(1), 16)
    return None


# ---------------------------------------------------------------------------
# hidraw
# ---------------------------------------------------------------------------
def find_hidraw(mac: str, configured: str | None = None) -> str | None:
    """Find the hidraw node that belongs to the remote."""
    if configured:
        return configured if os.path.exists(configured) else None

    mac = mac.upper()
    candidates: list[tuple[str, str]] = []

    for sys_path in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        uevent_path = Path(sys_path) / "device" / "uevent"
        try:
            uevent = uevent_path.read_text(encoding="utf-8")
        except OSError:
            continue
        candidates.append((sys_path, uevent))

        for line in uevent.splitlines():
            if not line.startswith("HID_UNIQ="):
                continue
            if line.split("=", 1)[1].strip().upper() == mac:
                return "/dev/" + os.path.basename(sys_path)

    # Fire TV remotes often expose HID_NAME=AR on the uhid node.
    for sys_path, uevent in candidates:
        if "HID_NAME=AR" in uevent:
            return "/dev/" + os.path.basename(sys_path)

    if candidates:
        _LOGGER.debug(
            "hidraw nodes found but none matched %s: %s",
            mac,
            [path for path, _ in candidates],
        )
    return None


def decode_report(report_id: int, payload: bytes) -> str:
    """Decode a Fire TV HID report into a button name."""
    if report_id == 0x01 and payload:
        return KEYBOARD.get(payload[0], "unknown")
    if report_id == 0x02 and len(payload) >= 2:
        return CONSUMER.get(int.from_bytes(payload[:2], "little"), "unknown")
    if report_id == 0xEF and payload:
        return APPS.get(payload[0], "unknown")
    return "unknown"


# ---------------------------------------------------------------------------
# MQTT bridge
# ---------------------------------------------------------------------------
class Bridge:
    """Publish Fire TV remote state and events to Home Assistant."""

    def __init__(self, options: dict[str, Any], mac: str) -> None:
        self.mac = mac.upper()
        self.slug = self.mac.replace(":", "").lower()
        self.prefix = str(
            options.get("discovery_prefix") or "homeassistant"
        ).rstrip("/")
        self.base = f"firetv_remote/{self.slug}"
        self.availability_topic = f"{self.base}/availability"
        self.button_topic = f"{self.base}/button"
        self.connected_topic = f"{self.base}/connected"
        self.battery_topic = f"{self.base}/battery"

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        username = options.get("mqtt_username")
        if username:
            self.client.username_pw_set(
                username, options.get("mqtt_password") or None
            )
        self.client.will_set(self.availability_topic, "offline", retain=True)
        self.client.on_connect = self._on_connect
        self.client.connect(
            str(options.get("mqtt_host") or "core-mosquitto"),
            int(options.get("mqtt_port") or 1883),
            60,
        )
        self.client.loop_start()

    def _on_connect(
        self,
        client: mqtt.Client,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        if int(reason_code) == 0:
            _LOGGER.info("Connected to MQTT")
            self.publish_discovery()
            client.publish(self.availability_topic, "online", retain=True)
        else:
            _LOGGER.error("MQTT connection failed: %s", reason_code)

    def _publish_config(
        self, component: str, object_id: str, payload: dict[str, Any]
    ) -> None:
        topic = (
            f"{self.prefix}/{component}/firetv_remote_{self.slug}"
            f"/{object_id}/config"
        )
        self.client.publish(topic, json.dumps(payload), retain=True)

    def publish_discovery(self) -> None:
        """Publish MQTT discovery for the remote."""
        device = {
            "identifiers": [f"firetv_remote_{self.slug}"],
            "name": f"Fire TV Remote {self.mac[-5:]}",
            "manufacturer": "Amazon",
            "model": "Fire TV Voice Remote",
            "connections": [["bluetooth", self.mac]],
        }
        origin = {"name": "Fire TV Remote Bridge", "sw_version": VERSION}
        common = {
            "device": device,
            "origin": origin,
            "availability_topic": self.availability_topic,
        }

        self._publish_config(
            "event",
            "button",
            {
                "name": "Button",
                "unique_id": f"{self.slug}_button",
                "state_topic": self.button_topic,
                "event_types": EVENT_TYPES,
                **common,
            },
        )
        self._publish_config(
            "binary_sensor",
            "connected",
            {
                "name": "Connected",
                "unique_id": f"{self.slug}_connected",
                "state_topic": self.connected_topic,
                "payload_on": "ON",
                "payload_off": "OFF",
                "device_class": "connectivity",
                **common,
            },
        )
        self._publish_config(
            "sensor",
            "battery",
            {
                "name": "Battery",
                "unique_id": f"{self.slug}_battery",
                "state_topic": self.battery_topic,
                "unit_of_measurement": "%",
                "device_class": "battery",
                "state_class": "measurement",
                **common,
            },
        )

    def publish_button(self, event_type: str, raw: str) -> None:
        """Publish a button event."""
        self.client.publish(
            self.button_topic,
            json.dumps({"event_type": event_type, "raw": raw}),
        )

    def publish_connected(self, connected: bool) -> None:
        """Publish connection state."""
        self.client.publish(
            self.connected_topic, "ON" if connected else "OFF", retain=True
        )

    def publish_battery(self, level: int | None) -> None:
        """Publish battery level when available."""
        if level is not None:
            self.client.publish(self.battery_topic, str(level), retain=True)


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------
def main() -> None:
    """Run the bridge."""
    options = load_options()
    logging.basicConfig(
        level=logging.DEBUG if options.get("debug") else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    mac = str(options.get("remote_mac") or "").strip().upper() or load_saved_mac()
    if not mac:
        while not mac:
            mac = scan_for_remote()
            if mac:
                break
            _LOGGER.warning(
                "No remote found. Put the remote in pairing mode (hold Home "
                "for ~10 s) and restart the add-on."
            )
            time.sleep(15)
        pair_remote(mac)
        save_mac(mac)
    elif not is_connected(mac):
        pair_remote(mac)

    _LOGGER.info("Using remote %s", mac)

    bridge: Bridge | None = None
    while bridge is None:
        try:
            bridge = Bridge(options, mac)
        except (OSError, ValueError) as err:
            _LOGGER.error("Could not connect to MQTT: %s", err)
            time.sleep(10)

    configured_hidraw = str(options.get("hidraw_path") or "").strip() or None
    fd: int | None = None
    last_status: bool | None = None
    last_battery: int | None = None

    while True:
        try:
            connected = is_connected(mac)
            if connected != last_status:
                _LOGGER.info("Connected: %s", connected)
                bridge.publish_connected(connected)
                last_status = connected

            battery = read_battery(mac)
            if battery is not None and battery != last_battery:
                bridge.publish_battery(battery)
                last_battery = battery

            path = find_hidraw(mac, configured_hidraw or None)
            if path is None:
                if fd is not None:
                    os.close(fd)
                    fd = None
                _LOGGER.debug("No hidraw node for %s yet", mac)
                time.sleep(5)
                continue

            if fd is None:
                _LOGGER.info("Reading HID reports from %s", path)
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)

            ready, _, _ = select.select([fd], [], [], 5.0)
            if not ready:
                continue

            data = os.read(fd, 4096)
            if not data:
                continue

            report_id, payload = data[0], data[1:]
            if not payload or set(payload) <= {0}:
                continue

            raw = f"{report_id:02X}:{payload.hex().upper()}"
            event_type = decode_report(report_id, payload)
            _LOGGER.debug(
                "Report %s -> %s (%s)", raw, event_type, payload.hex()
            )
            bridge.publish_button(event_type, raw)

        except OSError as err:
            _LOGGER.warning("HID read error: %s", err)
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
                fd = None
            time.sleep(2)
        except KeyboardInterrupt:
            break

    if fd is not None:
        os.close(fd)


if __name__ == "__main__":
    main()
