"""Summary characteristics replace individual reads only when proven equivalent."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.aquael_heater import ble

from .conftest import ADDRESS

# Heater payloads published by @maros22 (aquael-ultramax-bt, MIT).
HEAT = bytes.fromhex("01 60090000 fc080000 32000000 66090000 65090000")
SCHEDULE = bytes.fromhex("01 80700000 50270100 8c0a0000")
EXPECTED = {
    "enabled": True,
    "mode": "day_night",
    "day_or_fixed_temp_c": 24.0,
    "night_temp_c": 23.0,
    "max_watt": 50,
    "current_temp_corrected_c": 24.06,
    "current_temp_raw_c": 24.05,
    "sunrise_minutes": 8 * 60,
    "sunset_minutes": 21 * 60,
    "transition_minutes": 45,
}
STATE = {**EXPECTED, "calibration_c": 0.1}


class Heater:
    """GATT heater whose summaries mirror its individual characteristics."""

    def __init__(self, model=ble.MODEL_FLOW):
        self.uuids = ble.UUIDS_BY_MODEL[model]
        self.values = {
            "ENABLED": HEAT[:1], "DAY_OR_FIXED_TEMP": HEAT[1:5], "NIGHT_TEMP": HEAT[5:9],
            "MAX_WATT": HEAT[9:13], "CURRENT_TEMP_CORRECTED": HEAT[13:17],
            "CURRENT_TEMP_RAW": HEAT[17:21], "MODE": SCHEDULE[:1], "SUNRISE": SCHEDULE[1:5],
            "SUNSET": SCHEDULE[5:9], "TRANSITION_MINUTES": SCHEDULE[9:13],
            "CALIBRATION": ble.calibration_to_device(0.1),
        }
        self.overrides = {}
        self.has_summaries = True
        self.has_optional = False
        self.reads = []
        self.client = MagicMock(is_connected=True)
        self.client.read_gatt_char = AsyncMock(side_effect=self.read)
        self.client.write_gatt_char = AsyncMock(side_effect=self.write)
        self.client.disconnect = AsyncMock()
        self.client.services.get_characteristic.side_effect = (
            self.characteristic
        )

    def characteristic(self, uuid):
        optional = self.key(uuid) in ("DISPLAY_UNIT", "SOUND", "ALARM")
        return object() if (self.has_optional if optional else self.has_summaries) else None

    def key(self, uuid):
        return next(key for key, value in self.uuids.items() if value == uuid)

    async def read(self, uuid):
        key = self.key(uuid)
        self.reads.append(key)
        if key in self.overrides:
            value = self.overrides[key]
            if isinstance(value, Exception):
                raise value
            return bytearray(value)
        parts = {
            "HEAT_SUMMARY": ("ENABLED", "DAY_OR_FIXED_TEMP", "NIGHT_TEMP", "MAX_WATT",
                             "CURRENT_TEMP_CORRECTED", "CURRENT_TEMP_RAW"),
            "SCHEDULE_SUMMARY": ("MODE", "SUNRISE", "SUNSET", "TRANSITION_MINUTES"),
        }.get(key, (key,))
        return bytearray(b"".join(self.values[part] for part in parts))

    async def write(self, uuid, payload, response):
        self.values[self.key(uuid)] = payload

    def take_reads(self):
        reads, self.reads = self.reads, []
        return reads


@pytest.fixture(params=[ble.MODEL_FLOW, ble.MODEL_ULTRA])
async def setup(hass, request):
    heater = Heater(request.param)
    with patch.object(ble.bluetooth, "async_ble_device_from_address", return_value=MagicMock()), \
         patch.object(ble, "establish_connection", AsyncMock(return_value=heater.client)):
        client = ble.AquaelBluetoothClient(hass, ADDRESS, request.param)
        yield heater, client
        await client.disconnect()


def test_decode_summaries():
    assert ble.decode_summaries(HEAT, SCHEDULE) == EXPECTED


@pytest.mark.parametrize(("heat", "schedule"), [
    (HEAT[:-1], SCHEDULE), (HEAT, SCHEDULE[:-1]),
    (b"\x02" + HEAT[1:], SCHEDULE), (HEAT, b"\x02" + SCHEDULE[1:]),
])
def test_malformed_summaries_are_rejected(heat, schedule):
    with pytest.raises(ValueError):
        ble.decode_summaries(heat, schedule)


async def test_three_reads_after_cross_check(setup):
    heater, client = setup
    assert await client.read_state() == STATE
    assert len(heater.take_reads()) == 13

    assert await client.read_state() == STATE
    assert heater.take_reads() == ["HEAT_SUMMARY", "SCHEDULE_SUMMARY", "CALIBRATION"]


async def test_write_triggers_new_cross_check(setup):
    heater, client = setup
    await client.read_state()
    # A summary that does not follow the write must not hide the new value.
    heater.overrides["HEAT_SUMMARY"] = HEAT
    await client.set_target_temperature(26.0)
    for _ in range(4):
        assert (await client.read_state())["day_or_fixed_temp_c"] == 26.0
    assert client.summary_mode == ble.SUMMARY_DISABLED


async def test_missing_summaries_keep_individual_reads(setup):
    heater, client = setup
    heater.has_summaries = False
    for _ in range(2):
        assert await client.read_state() == STATE
        reads = heater.take_reads()
        assert len(reads) == 11 and "HEAT_SUMMARY" not in reads
    assert client.summary_mode == ble.SUMMARY_DISABLED


async def test_unreadable_summary_does_not_break_polling(setup):
    heater, client = setup
    heater.overrides["HEAT_SUMMARY"] = TimeoutError()
    for _ in range(4):
        assert await client.read_state() == STATE
    assert client.summary_mode == ble.SUMMARY_DISABLED


async def test_invalid_summary_falls_back_in_the_same_poll(setup):
    heater, client = setup
    await client.read_state()
    heater.overrides["HEAT_SUMMARY"] = b"\x01"
    assert await client.read_state() == STATE
    assert client.summary_mode == ble.SUMMARY_UNVERIFIED
    heater.overrides.clear()
    await client.read_state()
    assert client.summary_mode == ble.SUMMARY_ACTIVE


async def test_failed_summary_read_recovers_on_retry(setup):
    heater, client = setup
    await client.read_state()
    heater.overrides["HEAT_SUMMARY"] = TimeoutError()
    with pytest.raises(TimeoutError):
        await client.read_state()
    assert await client.read_state() == STATE


async def test_comparison_for_diagnostics(setup):
    heater, client = setup
    result = await client.read_summary_comparison()
    assert result["heat_raw"] == HEAT.hex(" ")
    assert result["individual"] == STATE
    assert result["decoded"] == EXPECTED
    assert result["mismatches"] == []

    heater.has_summaries = False
    assert (await client.read_summary_comparison())["available"] is False


@pytest.fixture
async def optional_setup(setup):
    heater, client = setup
    heater.has_optional = True
    heater.values |= {"DISPLAY_UNIT": b"\x01", "SOUND": b"\x00", "ALARM": b"\x01"}
    return heater, client


OPTIONAL = {"display_unit": "celsius", "sound": False, "alarm": True}


async def test_optional_settings_are_not_read_on_every_poll(optional_setup):
    heater, client = optional_setup
    assert await client.read_state() == {**STATE, **OPTIONAL}
    heater.take_reads()
    assert await client.read_state() == {**STATE, **OPTIONAL}
    assert len(heater.take_reads()) == 3


async def test_optional_write_is_read_back(optional_setup):
    heater, client = optional_setup
    await client.read_state()
    await client.set_display_unit("fahrenheit")
    await client.set_sound(True)
    await client.set_alarm(False)
    # Also when the heater reports the old value first.
    heater.overrides["SOUND"] = b"\x00"
    assert (await client.read_state())["sound"] is False
    heater.overrides.clear()
    state = await client.read_state()
    assert (state["display_unit"], state["sound"], state["alarm"]) == ("fahrenheit", True, False)


@pytest.mark.parametrize("bad", [TimeoutError(), b"\x02", b""])
async def test_bad_optional_setting_does_not_hide_the_state(optional_setup, bad):
    heater, client = optional_setup
    heater.overrides["SOUND"] = bad
    assert await client.read_state() == {**STATE, "display_unit": "celsius", "alarm": True}
