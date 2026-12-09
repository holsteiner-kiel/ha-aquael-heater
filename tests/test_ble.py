"""Payload conversion for the reverse-engineered GATT characteristics."""

import pytest

from custom_components.aquael_heater import ble


def test_temperature_round_trip():
    assert ble.device_to_temp(ble.temp_to_device(25.5)) == 25.5
    assert ble.temp_to_device(25.5) == (2550).to_bytes(4, "little")


def test_calibration_is_signed():
    assert ble.device_to_calibration(ble.calibration_to_device(-1.5)) == -1.5


def test_minutes_are_stored_as_seconds():
    assert ble.minutes_to_device(90) == (5400).to_bytes(4, "little")
    assert ble.device_to_minutes(ble.minutes_to_device(90)) == 90


def test_mode_mapping():
    assert ble.device_to_mode(b"\x00") == "fixed"
    assert ble.device_to_mode(b"\x01") == "day_night"
    assert ble.mode_to_device("day_night") == b"\x01"
    with pytest.raises(ValueError):
        ble.mode_to_device("unknown")


@pytest.mark.parametrize("payload", [b"", b"\x01\x00"])
def test_malformed_flag_is_rejected(payload):
    with pytest.raises(ValueError):
        ble.device_to_bool(payload)


def test_wrong_length_integer_is_rejected():
    with pytest.raises(ValueError):
        ble.u32le_to_int(b"\x01\x02")
