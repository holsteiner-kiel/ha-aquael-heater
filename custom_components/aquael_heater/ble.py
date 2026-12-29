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
    DISPLAY_UNITS,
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
    "HEAT_SUMMARY", "SCHEDULE_SUMMARY",
    "DISPLAY_UNIT", "SOUND", "ALARM",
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


def _strict_flag(data: bytes) -> int:
    if bytes(data) not in (b"\x00", b"\x01"):
        raise ValueError(f"Unexpected flag payload: {bytes(data).hex(' ')}")
    return data[0]


def device_to_unit(data: bytes) -> str:
    return DISPLAY_UNITS[_strict_flag(data)]


def unit_to_device(unit: str) -> bytes:
    return bytes([DISPLAY_UNITS.index(unit)])


def device_to_minutes(data: bytes) -> int:
    return u32le_to_int(data) // 60


def minutes_to_device(value_minutes: int) -> bytes:
    return int_to_u32le(int(value_minutes) * 60)


def _summary_flag(value: int) -> bytes:
    if value not in (0, 1):
        raise ValueError(f"Unexpected flag in summary: {value}")
    return bytes([value])


def decode_summaries(heat: bytes, schedule: bytes) -> dict[str, Any]:
    """Decode the two summary characteristics (everything except calibration).

    Layout documented by @maros22 in https://github.com/maros22/aquael-ultramax-bt.
    """
    heat, schedule = bytes(heat), bytes(schedule)
    if len(heat) != 21 or len(schedule) != 13:
        raise ValueError(
            f"Unexpected summary payloads: {heat.hex(' ')} / {schedule.hex(' ')}"
        )
    return {
        "enabled": device_to_bool(_summary_flag(heat[0])),
        "mode": device_to_mode(_summary_flag(schedule[0])),
        "day_or_fixed_temp_c": device_to_temp(heat[1:5]),
        "night_temp_c": device_to_temp(heat[5:9]),
        "max_watt": u32le_to_int(heat[9:13]),
        "current_temp_corrected_c": device_to_temp(heat[13:17]),
        "current_temp_raw_c": device_to_temp(heat[17:21]),
        "sunrise_minutes": device_to_minutes(schedule[1:5]),
        "sunset_minutes": device_to_minutes(schedule[5:9]),
        "transition_minutes": device_to_minutes(schedule[9:13]),
    }


# Measured values may change between two reads; settings must match exactly.
MEASURED_KEYS = ("current_temp_corrected_c", "current_temp_raw_c")
MEASURED_TOLERANCE_C = 0.3


def summary_mismatches(summary: dict[str, Any], state: dict[str, Any]) -> list[str]:
    """Return the keys whose summary value contradicts the individual read."""
    return [
        key
        for key, value in summary.items()
        if (
            abs(value - state[key]) > MEASURED_TOLERANCE_C
            if key in MEASURED_KEYS
            else value != state[key]
        )
    ]


# Summary reads are only used once a cross-check against the individual
# characteristics has passed, and are given up after repeated failed checks.
SUMMARY_UNVERIFIED = "unverified"
SUMMARY_ACTIVE = "active"
SUMMARY_DISABLED = "disabled"
SUMMARY_MAX_FAILED_CHECKS = 3

# Settings not every heater may offer: state key -> (characteristic, decoder).
OPTIONAL_SETTINGS = {
    "display_unit": ("DISPLAY_UNIT", device_to_unit),
    "sound": ("SOUND", lambda data: bool(_strict_flag(data))),
    "alarm": ("ALARM", lambda data: bool(_strict_flag(data))),
}
# They rarely change, so they are not part of every poll. After a write they
# are read on every refresh for a short time, to verify the new value.
OPTIONAL_REFRESH_SECONDS = 600
OPTIONAL_VERIFY_SECONDS = 15
OPTIONAL_READ_TIMEOUT = 5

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
        self.summary_mode = SUMMARY_UNVERIFIED
        self._summary_failed_checks = 0
        self._optional: dict[str, Any] = {}
        self._optional_next_read = 0.0
        self._optional_verify_until = 0.0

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

    async def _read_individual(self, client) -> dict[str, Any]:
        """Read every value from its own characteristic (11 reads)."""
        raw = {}
        for key in (
            "ENABLED", "MODE", "DAY_OR_FIXED_TEMP", "NIGHT_TEMP", "MAX_WATT",
            "CALIBRATION", "CURRENT_TEMP_CORRECTED", "CURRENT_TEMP_RAW",
            "SUNRISE", "SUNSET", "TRANSITION_MINUTES",
        ):
            raw[key] = await client.read_gatt_char(self._uuids[key])
        return {
            "enabled": device_to_bool(raw["ENABLED"]),
            "mode": device_to_mode(raw["MODE"]),
            "day_or_fixed_temp_c": device_to_temp(raw["DAY_OR_FIXED_TEMP"]),
            "night_temp_c": device_to_temp(raw["NIGHT_TEMP"]),
            "max_watt": u32le_to_int(raw["MAX_WATT"]),
            "calibration_c": device_to_calibration(raw["CALIBRATION"]),
            "current_temp_corrected_c": device_to_temp(raw["CURRENT_TEMP_CORRECTED"]),
            "current_temp_raw_c": device_to_temp(raw["CURRENT_TEMP_RAW"]),
            "sunrise_minutes": device_to_minutes(raw["SUNRISE"]),
            "sunset_minutes": device_to_minutes(raw["SUNSET"]),
            "transition_minutes": device_to_minutes(raw["TRANSITION_MINUTES"]),
        }

    async def _read_summary_payloads(self, client) -> tuple[bytes, bytes]:
        return (
            bytes(await client.read_gatt_char(self._uuids["HEAT_SUMMARY"])),
            bytes(await client.read_gatt_char(self._uuids["SCHEDULE_SUMMARY"])),
        )

    def _has_summaries(self, client) -> bool:
        return all(
            client.services.get_characteristic(self._uuids[key]) is not None
            for key in ("HEAT_SUMMARY", "SCHEDULE_SUMMARY")
        )

    async def _cross_check_summaries(self, client, state: dict[str, Any]) -> None:
        """Compare the summaries with individually read values; never raises."""
        try:
            if not self._has_summaries(client):
                self.summary_mode = SUMMARY_DISABLED
                _LOGGER.debug("Aquael %s has no summary characteristics", self.model)
                return
            summary = decode_summaries(*await self._read_summary_payloads(client))
            problem = summary_mismatches(summary, state)
        except Exception as err:  # noqa: BLE001 - the individual values are valid
            problem = repr(err)
        if not problem:
            self.summary_mode = SUMMARY_ACTIVE
            self._summary_failed_checks = 0
            _LOGGER.debug("Aquael %s summary cross-check passed", self.model)
            return
        self._summary_failed_checks += 1
        if self._summary_failed_checks >= SUMMARY_MAX_FAILED_CHECKS:
            self.summary_mode = SUMMARY_DISABLED
        _LOGGER.debug(
            "Aquael %s summary cross-check failed (%s/%s): %s",
            self.model, self._summary_failed_checks, SUMMARY_MAX_FAILED_CHECKS, problem,
        )

    async def _refresh_optional(self, client) -> None:
        """Read the optional settings when due; never raises."""
        now = time.monotonic()
        if now < self._optional_next_read and now >= self._optional_verify_until:
            return
        self._optional_next_read = now + OPTIONAL_REFRESH_SECONDS
        for key, (uuid_key, decode) in OPTIONAL_SETTINGS.items():
            uuid = self._uuids[uuid_key]
            try:
                if client.services.get_characteristic(uuid) is None:
                    self._optional.pop(key, None)
                    continue
                async with asyncio.timeout(OPTIONAL_READ_TIMEOUT):
                    self._optional[key] = decode(await client.read_gatt_char(uuid))
            except Exception as err:  # noqa: BLE001 - must not hide a valid state
                _LOGGER.debug("Optional Aquael setting %s not readable: %r", key, err)

    async def read_state(self) -> dict[str, Any]:
        async def read(client) -> dict[str, Any]:
            state = await read_core(client)
            await self._refresh_optional(client)
            return {**state, **self._optional}

        async def read_core(client) -> dict[str, Any]:
            if self.summary_mode == SUMMARY_ACTIVE:
                # Any failure below makes the next read start with a new check.
                self.summary_mode = SUMMARY_UNVERIFIED
                payloads = await self._read_summary_payloads(client)
                try:
                    state = decode_summaries(*payloads)
                except ValueError as err:
                    _LOGGER.debug("Invalid Aquael summary, reading individually: %s", err)
                else:
                    state["calibration_c"] = device_to_calibration(
                        await client.read_gatt_char(self._uuids["CALIBRATION"])
                    )
                    self.summary_mode = SUMMARY_ACTIVE
                    return state

            state = await self._read_individual(client)
            if self.summary_mode == SUMMARY_UNVERIFIED:
                await self._cross_check_summaries(client, state)
            return state

        state = await self._run("read", read)
        _LOGGER.debug("Read Aquael %s state (summaries %s): %s", self.model, self.summary_mode, state)
        return state

    async def read_summary_comparison(self) -> dict[str, Any]:
        """Read values both ways, for diagnostics only."""
        async def read(client) -> dict[str, Any]:
            individual = await self._read_individual(client)
            result: dict[str, Any] = {"individual": individual}
            if not self._has_summaries(client):
                return {**result, "available": False}
            heat, schedule = await self._read_summary_payloads(client)
            result |= {
                "available": True,
                "heat_raw": heat.hex(" "),
                "schedule_raw": schedule.hex(" "),
            }
            try:
                summary = decode_summaries(heat, schedule)
            except ValueError:
                return {**result, "decoded": None}
            return {
                **result,
                "decoded": summary,
                "mismatches": summary_mismatches(summary, individual),
            }

        return await self._run("summary comparison", read)

    async def read_status_json(self) -> str:
        """Read the undocumented status characteristic (diagnostics only)."""
        async def read(client) -> str:
            data = bytes(await client.read_gatt_char(self._uuids["STATUS_JSON"]))
            return data[:STATUS_JSON_MAX_BYTES].decode("utf-8", errors="replace")

        return await self._run("status read", read)

    async def write_char(self, uuid: str, payload: bytes) -> None:
        async def write(client) -> None:
            # Confirm that the summaries reflect the change before relying on them.
            if self.summary_mode == SUMMARY_ACTIVE:
                self.summary_mode = SUMMARY_UNVERIFIED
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

    async def _write_optional(self, uuid_key: str, payload: bytes) -> None:
        await self.write_char(self._uuids[uuid_key], payload)
        self._optional_verify_until = time.monotonic() + OPTIONAL_VERIFY_SECONDS

    async def set_display_unit(self, unit: str) -> None:
        await self._write_optional("DISPLAY_UNIT", unit_to_device(unit))

    async def set_sound(self, enabled: bool) -> None:
        await self._write_optional("SOUND", bytes([1 if enabled else 0]))

    async def set_alarm(self, enabled: bool) -> None:
        await self._write_optional("ALARM", bytes([1 if enabled else 0]))
