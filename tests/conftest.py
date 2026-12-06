"""Fixtures for the iLamp tests: a simulated lamp behind a fake Bleak client."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Generator
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

from homeassistant.core import HomeAssistant

from custom_components.ilamp import lamp as lamp_module
from custom_components.ilamp.lamp import OFF, ON, READ, RGB, RING, WRITE, _inner

ADDRESS = "AA:BB:CC:DD:EE:01"


@pytest.fixture(autouse=True)
def auto_setup(hass: HomeAssistant, enable_custom_integrations: None, mock_bluetooth: None) -> Generator[None]:
    """Load custom integrations, keep Bluetooth off the real hardware, speed up the protocol."""
    hass.config.language = "de"
    with (
        patch.object(lamp_module, "HEARTBEAT_INTERVAL", 0.01),
        patch.object(lamp_module, "STATE_POLL_INTERVAL", 0.01),
        patch.object(lamp_module, "COMMAND_GAP", 0),
        patch.object(lamp_module, "RECONNECT_DELAY", 0.01),
        patch.object(lamp_module, "IDLE_DELAY", 0.01),
    ):
        yield


def _frame(group: int, op: int, command: int, args: list[int]) -> bytes:
    body = _inner(group, op, command, args)
    return b"\x01\xfe\x00\x00\x41\x81" + (16 + len(body)).to_bytes(2, "little") + bytes(8) + body


class FakeLamp:
    """The lamp's side of the protocol, including its quirks."""

    def __init__(self) -> None:
        self.ring_on = False
        self.level = 8
        self.temp = 128
        self.rgb_on = False
        self.brightness = 200
        self.rgb = (255, 0, 0)
        self.mode = 0
        self.answer_reads = True
        self.ignore_power = False
        self.written: list[bytes] = []

    def handle(self, frame: bytes) -> list[bytes]:
        self.written.append(frame)
        if frame[4:6] != b"\x51\x81":
            return []  # handshake and heartbeat
        msg = frame[16:]
        group, op, command = msg[2], msg[3], msg[4]
        args = list(msg[5 : msg[1] - 1])
        if op == READ:
            if not self.answer_reads:
                return []
            if group == RING and command == 0x02:
                return [_frame(RING, READ, 0x02, [ON if self.ring_on else OFF, self.level])]
            if group == RING and command == 0x03:
                return [_frame(RING, READ, 0x03, [self.temp])]
            if group == RGB and command == 0x02:
                return [
                    _frame(RGB, READ, 0x02, [ON if self.rgb_on else OFF, self.brightness, *self.rgb, self.mode])
                ]
            return []
        if op == WRITE and not self.ignore_power:
            # every command for one light switches the other one off
            if group == RING:
                self.rgb_on = False
                if command == 0x01:
                    self.ring_on = args[0] == ON
                elif command == 0x02:
                    self.level = args[0]
                elif command == 0x03:
                    self.temp = args[0]
            elif group == RGB:
                self.ring_on = False
                if command == 0x01:
                    self.rgb_on = args[0] == ON
                elif command == 0x0C:
                    self.brightness, *rgb = args[:4]
                    self.rgb = tuple(rgb)
                elif command == 0x04:
                    self.mode = args[0]
        return []


class FakeClient:
    """Stands in for BleakClientWithServiceCache."""

    def __init__(self, lamp: FakeLamp, disconnected_callback: Callable[[Any], None]) -> None:
        self.lamp = lamp
        self.is_connected = True
        self._callback: Callable[[Any, bytearray], None] | None = None
        self._disconnected_callback = disconnected_callback
        self.fail_writes = False

    async def start_notify(self, _uuid: str, callback: Callable[[Any, bytearray], None]) -> None:
        self._callback = callback

    async def write_gatt_char(self, _uuid: str, frame: bytes, response: bool = False) -> None:
        if self.fail_writes:
            raise OSError("write failed")
        loop = asyncio.get_running_loop()
        for answer in self.lamp.handle(frame):
            loop.call_soon(self._callback, None, bytearray(answer))

    async def disconnect(self) -> None:
        self.is_connected = False

    def drop(self) -> None:
        """Simulate the lamp losing power."""
        self.is_connected = False
        self._disconnected_callback(self)


class Radio:
    """Controls what Bluetooth sees and the connections that are made."""

    def __init__(self) -> None:
        self.lamp = FakeLamp()
        self.clients: list[FakeClient] = []
        self.visible = True
        self.fail_connect = False
        self._time = 0.0

    def service_info(self, _hass: Any, address: str, connectable: bool = True) -> Any:
        if not self.visible:
            return None
        self._time += 1
        return SimpleNamespace(time=self._time, device=SimpleNamespace(address=address, name="iLamp"))

    async def establish_connection(self, _cls: Any, device: Any, _name: str, **kwargs: Any) -> FakeClient:
        assert kwargs["ble_device_callback"]() is not None
        if self.fail_connect:
            raise OSError("connect failed")
        client = FakeClient(self.lamp, kwargs["disconnected_callback"])
        self.clients.append(client)
        return client


@pytest.fixture
def radio() -> Generator[Radio]:
    radio = Radio()
    with (
        patch("homeassistant.components.bluetooth.async_last_service_info", radio.service_info),
        patch(
            "homeassistant.components.bluetooth.async_ble_device_from_address",
            lambda _hass, address, connectable=True: SimpleNamespace(address=address) if radio.visible else None,
        ),
        patch.object(lamp_module, "establish_connection", radio.establish_connection),
    ):
        yield radio
