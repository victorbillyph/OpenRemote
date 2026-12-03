"""BLE connection manager for the Open Controller integration."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime, timedelta

from bleak import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components.bluetooth import (
    BluetoothCallbackMatcher,
    BluetoothScanningMode,
    BluetoothServiceInfoBleak,
    async_ble_device_from_address,
    async_register_callback,
    async_track_unavailable,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import (
    BATTERY_LEVEL_CHAR_UUID,
    BATTERY_POLL_INTERVAL,
    CONF_ADDRESS,
    CONF_BUTTON_MAP,
    CONF_NAME,
    DEFAULT_BUTTON_MAP,
    DEFAULT_NAME,
    HID_REPORT_CHAR_UUID,
    HID_SERVICE_UUID,
)

_LOGGER = logging.getLogger(__name__)

ReportListener = Callable[[str, str], None]
StateListener = Callable[[], None]


class OpenControllerDevice:
    """Manage the BLE connection and reports for one remote control."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the device manager."""
        self.hass = hass
        self.entry = entry
        self.address: str = entry.data[CONF_ADDRESS]
        self.name: str = entry.data.get(CONF_NAME) or DEFAULT_NAME
        self.button_map: dict[str, str] = dict(
            entry.options.get(CONF_BUTTON_MAP, DEFAULT_BUTTON_MAP)
        )

        self._client: BleakClientWithServiceCache | None = None
        self._connect_task: asyncio.Task[None] | None = None
        self._connect_lock = asyncio.Lock()
        self._unsub: list[Callable[[], None]] = []
        self._report_listeners: list[ReportListener] = []
        self._state_listeners: list[StateListener] = []

        self._battery: int | None = None
        self._rssi: int | None = None
        self._last_seen: datetime | None = None
        self._last_report: str | None = None
        self._connected = False
        self._seen = False

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------
    @property
    def client(self) -> BleakClientWithServiceCache | None:
        """Return the active BLE client, if any."""
        return self._client

    @property
    def connected(self) -> bool:
        """Return True when a GATT connection is active."""
        return (
            self._connected
            and self._client is not None
            and self._client.is_connected
        )

    @property
    def available(self) -> bool:
        """Return True when the remote is connected or recently seen."""
        return self.connected or self._seen

    @property
    def battery(self) -> int | None:
        """Return the last battery level in percent."""
        return self._battery

    @property
    def rssi(self) -> int | None:
        """Return the last RSSI in dBm."""
        return self._rssi

    @property
    def last_seen(self) -> datetime | None:
        """Return when the remote was last seen."""
        return self._last_seen

    @property
    def last_report(self) -> str | None:
        """Return the last raw HID report as hex."""
        return self._last_report

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def async_start(self) -> None:
        """Start listening for advertisements and reports."""
        self._unsub.append(
            async_register_callback(
                self.hass,
                self._async_on_advertisement,
                BluetoothCallbackMatcher(address=self.address, connectable=True),
                BluetoothScanningMode.PASSIVE,
            )
        )
        self._unsub.append(
            async_track_unavailable(
                self.hass,
                self._async_on_unavailable,
                self.address,
                connectable=True,
            )
        )
        self._unsub.append(
            async_track_time_interval(
                self.hass,
                self._async_poll_battery,
                timedelta(seconds=BATTERY_POLL_INTERVAL),
            )
        )

        if async_ble_device_from_address(self.hass, self.address, connectable=True):
            self._schedule_connect()

    async def async_stop(self) -> None:
        """Stop listening and disconnect."""
        for unsub in self._unsub:
            unsub()
        self._unsub.clear()

        if self._connect_task is not None:
            self._connect_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._connect_task
            self._connect_task = None

        client = self._client
        self._client = None
        self._connected = False
        if client is not None and client.is_connected:
            with suppress(BleakError, EOFError):
                await client.disconnect()

        self._report_listeners.clear()
        self._state_listeners.clear()

    # ------------------------------------------------------------------
    # Listeners
    # ------------------------------------------------------------------
    @callback
    def async_add_report_listener(
        self, listener: ReportListener
    ) -> Callable[[], None]:
        """Register a listener for raw HID reports."""
        self._report_listeners.append(listener)

        @callback
        def remove() -> None:
            if listener in self._report_listeners:
                self._report_listeners.remove(listener)

        return remove

    @callback
    def async_add_state_listener(
        self, listener: StateListener
    ) -> Callable[[], None]:
        """Register a listener for state changes."""
        self._state_listeners.append(listener)

        @callback
        def remove() -> None:
            if listener in self._state_listeners:
                self._state_listeners.remove(listener)

        return remove

    @callback
    def _notify_state(self) -> None:
        """Notify every state listener."""
        for listener in list(self._state_listeners):
            listener()

    # ------------------------------------------------------------------
    # Bluetooth callbacks
    # ------------------------------------------------------------------
    @callback
    def _async_on_advertisement(
        self, service_info: BluetoothServiceInfoBleak, change: object
    ) -> None:
        """Handle an advertisement from the remote."""
        self._last_seen = dt_util.utcnow()
        self._rssi = service_info.rssi
        self._seen = True
        if not self.connected:
            self._schedule_connect()
        self._notify_state()

    @callback
    def _async_on_unavailable(self, service_info: BluetoothServiceInfoBleak) -> None:
        """Handle the remote becoming unavailable."""
        self._seen = False
        self._rssi = None
        self._notify_state()

    @callback
    def _schedule_connect(self) -> None:
        """Schedule a connection attempt if one is not running."""
        if self._connect_task is not None and not self._connect_task.done():
            return
        self._connect_task = self.hass.async_create_task(self._async_connect())

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------
    async def _async_connect(self) -> None:
        """Connect to the remote and subscribe to HID reports."""
        async with self._connect_lock:
            if self.connected:
                return

            device = async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            if device is None:
                _LOGGER.debug("Remote %s is not in range", self.address)
                return

            try:
                client = await establish_connection(
                    BleakClientWithServiceCache,
                    device,
                    self.name,
                    disconnected_callback=self._async_on_disconnect,
                )
            except (BleakError, EOFError, TimeoutError) as err:
                _LOGGER.debug("Could not connect to %s: %s", self.address, err)
                return
            except Exception:  # noqa: BLE001
                _LOGGER.exception(
                    "Unexpected error connecting to %s", self.address
                )
                return

            self._client = client
            self._connected = True
            self._seen = True
            _LOGGER.debug("Connected to %s", self.address)

            try:
                await client.pair()
            except (BleakError, EOFError, NotImplementedError, TimeoutError) as err:
                _LOGGER.debug(
                    "Pairing with %s was not needed or failed: %s",
                    self.address,
                    err,
                )

            await self._async_subscribe(client)
            self._notify_state()
            self.hass.async_create_task(self._async_read_battery())

    @callback
    def _async_on_disconnect(self, client: BleakClientWithServiceCache) -> None:
        """Handle a disconnect."""
        _LOGGER.debug("Disconnected from %s", self.address)
        self._connected = False
        self._client = None
        self._notify_state()

    async def _async_subscribe(self, client: BleakClientWithServiceCache) -> None:
        """Subscribe to every notify/indicate HID report characteristic."""
        for service in client.services:
            if service.uuid.lower() != HID_SERVICE_UUID:
                continue
            for characteristic in service.characteristics:
                if characteristic.uuid.lower() != HID_REPORT_CHAR_UUID:
                    continue
                if (
                    "notify" not in characteristic.properties
                    and "indicate" not in characteristic.properties
                ):
                    continue
                try:
                    await client.start_notify(
                        characteristic, self._async_on_hid_report
                    )
                except (BleakError, EOFError, TimeoutError) as err:
                    _LOGGER.debug(
                        "Could not subscribe to %s on %s: %s",
                        characteristic.uuid,
                        self.address,
                        err,
                    )

    @callback
    def _async_on_hid_report(self, characteristic: object, data: bytearray) -> None:
        """Handle a raw HID report."""
        raw = bytes(data).hex().upper()
        self._last_report = raw
        self._last_seen = dt_util.utcnow()
        event_type = self.button_map.get(raw, "raw")
        _LOGGER.debug("HID report from %s: %s (%s)", self.address, raw, event_type)
        for listener in list(self._report_listeners):
            listener(event_type, raw)

    # ------------------------------------------------------------------
    # Battery
    # ------------------------------------------------------------------
    async def _async_poll_battery(self, now: datetime) -> None:
        """Poll the battery level periodically."""
        await self._async_read_battery()

    async def _async_read_battery(self) -> None:
        """Read the battery level characteristic."""
        client = self._client
        if client is None or not client.is_connected:
            return
        try:
            data = await client.read_gatt_char(BATTERY_LEVEL_CHAR_UUID)
        except (BleakError, EOFError, TimeoutError) as err:
            _LOGGER.debug("Could not read battery from %s: %s", self.address, err)
            return
        if data:
            self._battery = int(data[0])
            self._notify_state()
