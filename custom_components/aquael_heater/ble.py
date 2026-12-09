from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant

from . import const
from .const import (
    DEFAULT_NAME,
    MODE_DAY_NIGHT,
    MODE_FIXED,
    MODEL_FLOW,
    MODEL_ULTRA,
)

_LOGGER = logging.getLogger(__name__)


class AquaelBluetoothError(Exception):
    """Base Aquael Bluetooth error."""


class AquaelDeviceNotFoundError(AquaelBluetoothError):
    """Aquael device was not found by Home Assistant Bluetooth."""


_UUID_KEYS = (
    "ENABLED", "MODE", "DAY_OR_FIXED_TEMP", "NIGHT_TEMP", "MAX_WATT",
    "CALIBRATION", "CURRENT_TEMP_CORRECTED", "CURRENT_TEMP_RAW",
    "SUNRISE", "SUNSET", "TRANSITION_MINUTES", "STATUS_JSON",
)

# GATT characteristics per model (Ultra support contributed by
# @gorylaliasgonzo-coder, verified on an Ultra Heater Pro BT).
UUIDS_BY_MODEL: dict[str, dict[str, str]] = {
    MODEL_FLOW: {key: getattr(const, f"UUID_{key}") for key in _UUID_KEYS},
    MODEL_ULTRA: {key: getattr(const, f"UUID_{key}_ULTRA") for key in _UUID_KEYS},
}


def u32le_to_int(data: bytes) -> int:
    if len(data) != 4:
        raise ValueError(f"Expected 4 bytes, got {len(data)}: {data.hex(' ')}")
    return int.from_bytes(data, byteorder="little", signed=False)


def s32le_to_int(data: bytes) -> int:
    if len(data) != 4:
        raise ValueError(f"Expected 4 bytes, got {len(data)}: {data.hex(' ')}")
    return int.from_bytes(data, byteorder="little", signed=True)


def int_to_u32le(value: int) -> bytes:
    if value < 0:
        raise ValueError("Value must be >= 0")
    return value.to_bytes(4, byteorder="little", signed=False)


def int_to_s32le(value: int) -> bytes:
    return value.to_bytes(4, byteorder="little", signed=True)


def device_to_temp(data: bytes) -> float:
    return u32le_to_int(data) / 100.0


def temp_to_device(temp_c: float) -> bytes:
    return int_to_u32le(int(round(temp_c * 100)))


def device_to_calibration(data: bytes) -> float:
    return s32le_to_int(data) / 100.0


def calibration_to_device(calibration_c: float) -> bytes:
    return int_to_s32le(int(round(calibration_c * 100)))


def device_to_bool(data: bytes) -> bool:
    if len(data) != 1:
        raise ValueError(f"Unexpected flag payload: {data.hex(' ')}")
    return data[0] == 1


def device_to_mode(data: bytes) -> str:
    if len(data) != 1:
        raise ValueError(f"Unexpected mode payload: {data.hex(' ')}")
    return MODE_DAY_NIGHT if data[0] == 1 else MODE_FIXED


def mode_to_device(mode: str) -> bytes:
    if mode == MODE_FIXED:
        return bytes([0])
    if mode == MODE_DAY_NIGHT:
        return bytes([1])
    raise ValueError(f"Unsupported Aquael mode: {mode}")


def device_to_minutes(data: bytes) -> int:
    return u32le_to_int(data) // 60


def minutes_to_device(value_minutes: int) -> bytes:
    return int_to_u32le(int(value_minutes) * 60)


# Keep the GATT connection briefly after an operation, so a write and its
# verification reads share one connection. Long enough for the write/verify
# sequence, short enough not to occupy a Bluetooth proxy slot between polls.
IDLE_DISCONNECT_SECONDS = 15
STATUS_JSON_MAX_BYTES = 2048


class AquaelBluetoothClient:
    """Bluetooth client for Aquael Flow and Ultra Heater BT."""

    def __init__(self, hass: HomeAssistant, address: str, model: str = MODEL_FLOW) -> None:
        if model not in UUIDS_BY_MODEL:
            raise ValueError(f"Unsupported Aquael heater model: {model}")
        self.hass = hass
        self.address = address
        self.model = model
        self._uuids = UUIDS_BY_MODEL[model]
        # One GATT operation at a time, including post-write verification.
        self._operation_lock = asyncio.Lock()
        self._client: BleakClientWithServiceCache | None = None
        self._idle_handle: asyncio.TimerHandle | None = None
        self.connections_opened = 0

    def _ble_device(self):
        ble_device = bluetooth.async_ble_device_from_address(
            self.hass, self.address, connectable=True,
        )
        if ble_device is None:
            raise AquaelDeviceNotFoundError(
                f"Aquael Heater not found by HA Bluetooth: {self.address}"
            )
        return ble_device

    def _on_disconnected(self, client: BleakClientWithServiceCache) -> None:
        if client is self._client:
            _LOGGER.debug("Aquael Heater %s disconnected", self.address)
            self._client = None

    async def _ensure_connected(self) -> BleakClientWithServiceCache:
        self._cancel_idle_disconnect()
        if self._client is not None and self._client.is_connected:
            return self._client

        ble_device = self._ble_device()
        _LOGGER.debug("Connecting to Aquael Heater %s (BLE device %r)", self.address, ble_device)
        started = time.monotonic()
        try:
            self._client = await establish_connection(
                BleakClientWithServiceCache,
                ble_device,
                self.model or DEFAULT_NAME,
                disconnected_callback=self._on_disconnected,
                # Pick the best currently reachable adapter/proxy on retries.
                ble_device_callback=self._ble_device,
                timeout=20,
            )
        except Exception:
            _LOGGER.debug(
                "Aquael BLE connection failed after %.2fs", time.monotonic() - started,
                exc_info=True,
            )
            raise
        self.connections_opened += 1
        _LOGGER.debug("Aquael BLE connection established in %.2fs", time.monotonic() - started)
        return self._client

    def _cancel_idle_disconnect(self) -> None:
        if self._idle_handle is not None:
            self._idle_handle.cancel()
            self._idle_handle = None

    def _schedule_idle_disconnect(self) -> None:
        self._cancel_idle_disconnect()
        self._idle_handle = self.hass.loop.call_later(
            IDLE_DISCONNECT_SECONDS,
            lambda: self.hass.async_create_background_task(
                self._idle_disconnect(), "aquael_heater idle disconnect",
            ),
        )

    async def _idle_disconnect(self) -> None:
        async with self._operation_lock:
            self._idle_handle = None
            await self._drop_connection()

    async def _drop_connection(self) -> None:
        client, self._client = self._client, None
        if client is None:
            return
        try:
            await client.disconnect()
        except Exception:
            _LOGGER.debug("Aquael BLE disconnect failed", exc_info=True)

    async def disconnect(self) -> None:
        """Close the connection now (used on unload)."""
        self._cancel_idle_disconnect()
        async with self._operation_lock:
            await self._drop_connection()

    async def _run(self, operation: str, func):
        """Run one GATT operation on the shared connection."""
        async with self._operation_lock:
            started = time.monotonic()
            try:
                client = await self._ensure_connected()
                result = await func(client)
            except Exception:
                _LOGGER.debug(
                    "Aquael BLE %s failed after %.2fs", operation, time.monotonic() - started,
                    exc_info=True,
                )
                # A failed operation leaves the link in an unknown state.
                await self._drop_connection()
                raise
            _LOGGER.debug("Aquael BLE %s completed in %.2fs", operation, time.monotonic() - started)
            self._schedule_idle_disconnect()
            return result

    async def read_state(self) -> dict[str, Any]:
        async def read(client) -> dict[str, Any]:
            raw = {}
            for key, uuid_key in (
                ("enabled", "ENABLED"),
                ("mode", "MODE"),
                ("day", "DAY_OR_FIXED_TEMP"),
                ("night", "NIGHT_TEMP"),
                ("max_watt", "MAX_WATT"),
                ("calibration", "CALIBRATION"),
                ("current_corrected", "CURRENT_TEMP_CORRECTED"),
                ("current_raw", "CURRENT_TEMP_RAW"),
                ("sunrise", "SUNRISE"),
                ("sunset", "SUNSET"),
                ("transition", "TRANSITION_MINUTES"),
            ):
                raw[key] = await client.read_gatt_char(self._uuids[uuid_key])
            return {
                "enabled": device_to_bool(raw["enabled"]),
                "mode": device_to_mode(raw["mode"]),
                "day_or_fixed_temp_c": device_to_temp(raw["day"]),
                "night_temp_c": device_to_temp(raw["night"]),
                "max_watt": u32le_to_int(raw["max_watt"]),
                "calibration_c": device_to_calibration(raw["calibration"]),
                "current_temp_corrected_c": device_to_temp(raw["current_corrected"]),
                "current_temp_raw_c": device_to_temp(raw["current_raw"]),
                "sunrise_minutes": device_to_minutes(raw["sunrise"]),
                "sunset_minutes": device_to_minutes(raw["sunset"]),
                "transition_minutes": device_to_minutes(raw["transition"]),
            }

        state = await self._run("read", read)
        _LOGGER.debug("Read Aquael %s state: %s", self.model, state)
        return state

    async def read_status_json(self) -> str:
        """Read the undocumented status characteristic (diagnostics only)."""
        async def read(client) -> str:
            data = bytes(await client.read_gatt_char(self._uuids["STATUS_JSON"]))
            return data[:STATUS_JSON_MAX_BYTES].decode("utf-8", errors="replace")

        return await self._run("status read", read)

    async def write_char(self, uuid: str, payload: bytes) -> None:
        async def write(client) -> None:
            _LOGGER.debug(
                "Writing Aquael %s characteristic %s payload=%s", self.model, uuid, payload.hex(" "),
            )
            await client.write_gatt_char(uuid, payload, response=True)

        await self._run("write", write)

    async def set_enabled(self, enabled: bool) -> None:
        await self.write_char(self._uuids["ENABLED"], bytes([1 if enabled else 0]))

    async def set_target_temperature(self, temperature: float) -> None:
        await self.write_char(self._uuids["DAY_OR_FIXED_TEMP"], temp_to_device(temperature))

    async def set_night_temperature(self, temperature: float) -> None:
        await self.write_char(self._uuids["NIGHT_TEMP"], temp_to_device(temperature))

    async def set_max_watt(self, watt: int) -> None:
        await self.write_char(self._uuids["MAX_WATT"], int_to_u32le(watt))

    async def set_calibration(self, calibration: float) -> None:
        await self.write_char(self._uuids["CALIBRATION"], calibration_to_device(calibration))

    async def set_mode(self, mode: str) -> None:
        await self.write_char(self._uuids["MODE"], mode_to_device(mode))

    async def set_sunrise_minutes(self, minutes: int) -> None:
        await self.write_char(self._uuids["SUNRISE"], minutes_to_device(minutes))

    async def set_sunset_minutes(self, minutes: int) -> None:
        await self.write_char(self._uuids["SUNSET"], minutes_to_device(minutes))

    async def set_transition_minutes(self, minutes: int) -> None:
        await self.write_char(self._uuids["TRANSITION_MINUTES"], minutes_to_device(minutes))
