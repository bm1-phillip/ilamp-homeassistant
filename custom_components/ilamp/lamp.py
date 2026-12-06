"""Protocol and connection handling for i_Lamp Bluetooth ceiling lamps.

Protocol: https://github.com/OzDomer/ilamp. Commands go to 0x8877 with write
response, answers arrive as notifications on 0x8888. Every command is checked
by reading the state back from the lamp.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
import logging
from typing import TYPE_CHECKING, Any

from bleak.backends.device import BLEDevice
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)

WRITE_UUID = "00008877-0000-1000-8000-00805f9b34fb"
NOTIFY_UUID = "00008888-0000-1000-8000-00805f9b34fb"

RING = 0x01  # white main light
RGB = 0x02  # coloured light
READ, WRITE, REPORT = 0x02, 0x03, 0x04
ON, OFF = 0x01, 0x02

MODES = {"normal": 0, "pulse": 1, "music": 3, "rainbow": 4, "candle": 6, "sleep": 7}
RING_LEVEL_MAX = 16

HEARTBEAT_INTERVAL = 0.5
HEARTBEAT_MAX_FAILURES = 6
STATE_POLL_INTERVAL = 0.2
COMMAND_GAP = 0.3
RECONNECT_DELAY = 1
IDLE_DELAY = 2


def _wrap(ptype: bytes, body: bytes = b"") -> bytes:
    return b"\x01\xfe\x00\x00" + ptype + (16 + len(body)).to_bytes(2, "little") + bytes(8) + body


def _inner(group: int, op: int, cmd: int, args: bytes | list[int] = b"") -> bytes:
    msg = bytearray([0x0D, 0, group, op, cmd, *args, 0x0E])
    msg[1] = len(msg)
    msg += bytes((-len(msg)) % 4)
    return bytes(msg)


def cmd(group: int, op: int, command: int, args: bytes | list[int] = b"") -> bytes:
    """Build a command frame."""
    return _wrap(b"\x51\x81", _inner(group, op, command, args))


HANDSHAKE = (
    _wrap(b"\x00\x00", _inner(0xFF, READ, 0x04)),
    _wrap(b"\x00\x00", _inner(0xFF, WRITE, 0x04, [0x01])),
)
HEARTBEAT = _wrap(b"\x51\x00")
READ_RING = cmd(RING, READ, 0x02, [0, 0])
READ_RING_TEMP = cmd(RING, READ, 0x03, [0])
READ_RGB = cmd(RGB, READ, 0x02, bytes(6))


def ring_power(on: bool) -> bytes:
    return cmd(RING, WRITE, 0x01, [ON if on else OFF])


def ring_level(level: int) -> bytes:
    return cmd(RING, WRITE, 0x02, [max(0, min(RING_LEVEL_MAX, level))])


def ring_temperature(value: int) -> bytes:
    return cmd(RING, WRITE, 0x03, [max(0, min(255, value))])


def rgb_power(on: bool) -> bytes:
    return cmd(RGB, WRITE, 0x01, [ON if on else OFF])


def rgb_color(brightness: int, r: int, g: int, b: int) -> bytes:
    return cmd(RGB, WRITE, 0x0C, [brightness, r, g, b])


def rgb_mode(mode: int) -> bytes:
    return cmd(RGB, WRITE, 0x04, [mode])


def someone_home(hass: HomeAssistant) -> bool:
    """Return True if at least one person is at home."""
    return any(state.state == "home" for state in hass.states.async_all("person"))


def _error(key: str, **placeholders: str) -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN, translation_key=key, translation_placeholders=placeholders or None
    )


@dataclass
class RingState:
    """State of the white main light."""

    on: bool | None = None
    level: int | None = None
    temp: int | None = None


@dataclass
class RgbState:
    """State of the coloured light."""

    on: bool | None = None
    brightness: int | None = None
    rgb: tuple[int, int, int] | None = None
    mode: int | None = None


class ILamp:
    """One lamp with a permanent, self-healing connection."""

    def __init__(self, hass: HomeAssistant, name: str, address: str) -> None:
        self.hass = hass
        self.name = name
        self.address = address.upper()
        self.ring = RingState()
        self.rgb = RgbState()
        self._client: BleakClientWithServiceCache | None = None
        self._connected = asyncio.Event()
        self._was_available = False
        self._unavailable_logged = False
        self._write_lock = asyncio.Lock()
        self._command_lock = asyncio.Lock()
        self._fresh: set[str] = set()
        self._listeners: list[Callable[[], None]] = []
        self._task: asyncio.Task[None] | None = None
        self.block_when_away = False

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def _notify_listeners(self) -> None:
        for listener in list(self._listeners):
            listener()

    def start(self, entry: ConfigEntry) -> None:
        self._task = entry.async_create_background_task(self.hass, self._run(), f"ilamp {self.address}")

    async def stop(self) -> None:
        self._was_available = False  # a deliberate stop is not an outage
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        await self._disconnect()

    async def _run(self) -> None:
        # The lamp stops advertising after a while and only keeps awake while
        # connected, so connect as soon as a new advertisement shows up and
        # retry at once after a drop. Unchanged advertisements fire no
        # callback, so poll the last one HA has seen.
        last_seen = None
        retries_left = 0
        while True:
            info = bluetooth.async_last_service_info(self.hass, self.address, connectable=True)
            if info is None or (retries_left == 0 and info.time == last_seen):
                await asyncio.sleep(IDLE_DELAY)
                continue
            last_seen = info.time
            was_connected = False
            try:
                await self._connect(info.device)
                was_connected = True
                await self._heartbeat()
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("%s: connection lost or failed: %s", self.name, err)
            await self._disconnect()
            if was_connected:
                retries_left = 5
            if retries_left > 0:
                retries_left -= 1
                await asyncio.sleep(RECONNECT_DELAY)
            else:
                await asyncio.sleep(IDLE_DELAY)

    async def _heartbeat(self) -> None:
        failures = 0
        while self._client is not None and self._client.is_connected:
            try:
                await self._write(HEARTBEAT)
                failures = 0
            except HomeAssistantError:
                raise
            except Exception as err:
                # a single lost write on a weak link is not a lost connection
                failures += 1
                _LOGGER.debug("%s: heartbeat failed (%s): %s", self.name, failures, err)
                if failures >= HEARTBEAT_MAX_FAILURES:
                    raise
            await asyncio.sleep(HEARTBEAT_INTERVAL)

    async def _connect(self, device: BLEDevice) -> None:
        self._client = await establish_connection(
            BleakClientWithServiceCache,
            device,
            self.name,
            max_attempts=3,
            disconnected_callback=lambda _client: self.hass.loop.call_soon_threadsafe(self._set_connected, False),
            # on a retry use whichever adapter or proxy hears the lamp best now
            ble_device_callback=lambda: bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            or device,
        )
        await self._client.start_notify(NOTIFY_UUID, self._on_notify)
        for frame in HANDSHAKE:
            await self._write(frame)
        await self.read_state()
        self._set_connected(True)

    async def _disconnect(self) -> None:
        client, self._client = self._client, None
        self._set_connected(False)
        if client is not None and client.is_connected:
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001
                _LOGGER.debug("%s: disconnect failed", self.name, exc_info=True)

    def _set_connected(self, value: bool) -> None:
        if self.connected == value:
            return
        if value:
            self._connected.set()
            if self._unavailable_logged:
                _LOGGER.info("%s is available again", self.name)
                self._unavailable_logged = False
            self._was_available = True
        else:
            self._connected.clear()
            if self._was_available and not self._unavailable_logged:
                _LOGGER.info("%s is unavailable", self.name)
                self._unavailable_logged = True
        self._notify_listeners()

    async def _write(self, frame: bytes) -> None:
        async with self._write_lock:
            client = self._client
            if client is None:
                raise _error("not_connected", name=self.name)
            await client.write_gatt_char(WRITE_UUID, frame, response=True)

    def _on_notify(self, _char: Any, data: bytearray) -> None:
        data = bytes(data)
        if data[4:6] != b"\x41\x00":  # skip heartbeat answers
            _LOGGER.debug("%s RX %s", self.name, data.hex())
        if len(data) < 21 or data[:4] != b"\x01\xfe\x00\x00" or data[4:6] != b"\x41\x81":
            return
        msg = data[16:]
        if msg[0] != 0x0D or len(msg) < msg[1]:
            return
        group, op, command = msg[2], msg[3], msg[4]
        args = msg[5 : msg[1] - 1]
        if group == RING and op in (READ, REPORT):
            if ((op == REPORT and command == 0x01) or (op == READ and command == 0x02)) and len(args) >= 2:
                self.ring.on = args[0] == ON
                self.ring.level = args[1]
                self._fresh.add("ring")
            elif command == 0x03 and len(args) >= 1:
                self.ring.temp = args[0]
                self._fresh.add("temp")
            else:
                return
        elif group == RGB and op in (READ, REPORT) and len(args) >= 6 and (op == REPORT or command == 0x02):
            self.rgb.on = args[0] == ON
            self.rgb.brightness = args[1]
            self.rgb.rgb = (args[2], args[3], args[4])
            self.rgb.mode = args[5]
            self._fresh.add("rgb")
        else:
            return
        self.hass.loop.call_soon_threadsafe(self._notify_listeners)

    async def read_state(self) -> None:
        self._fresh.clear()
        for frame in (READ_RGB, READ_RING, READ_RING_TEMP):
            await self._write(frame)
        for _ in range(25):
            if {"ring", "rgb", "temp"} <= self._fresh:
                return
            await asyncio.sleep(STATE_POLL_INTERVAL)
        # the temperature answer is optional, power and level are not
        if not {"ring", "rgb"} <= self._fresh:
            raise _error("no_state", name=self.name)

    async def command(self, frames: list[bytes], *, turns_on: bool = False) -> None:
        """Send frames, then read the state back from the lamp."""
        if turns_on and self.block_when_away and not someone_home(self.hass):
            raise _error("nobody_home")
        if not self.connected:
            raise _error("unreachable", name=self.name)
        async with self._command_lock:
            try:
                for frame in frames:
                    _LOGGER.debug("%s TX %s", self.name, frame.hex())
                    await self._write(frame)
                    await asyncio.sleep(COMMAND_GAP)
                await self.read_state()
            except HomeAssistantError:
                raise
            except Exception as err:
                raise _error("connection_lost", name=self.name, error=str(err)) from err
        self._notify_listeners()
