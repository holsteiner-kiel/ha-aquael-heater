"""Shared fixtures; BLE is always mocked, no hardware or Bluetooth stack needed."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aquael_heater.const import CONF_ADDRESS, DOMAIN

ADDRESS = "AA:BB:CC:DD:EE:FF"

SAMPLE_STATE = {
    "enabled": True,
    "mode": "day_night",
    "day_or_fixed_temp_c": 25.5,
    "night_temp_c": 24.0,
    "max_watt": 200,
    "calibration_c": -0.3,
    "current_temp_corrected_c": 25.2,
    "current_temp_raw_c": 25.5,
    "sunrise_minutes": 7 * 60,
    "sunset_minutes": 21 * 60 + 30,
    "transition_minutes": 60,
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def skip_bluetooth_dependencies(hass):
    # The manifest depends on bluetooth_adapters; tests mock BLE entirely.
    hass.config.components.update({"bluetooth", "bluetooth_adapters"})
    yield


@pytest.fixture(autouse=True)
def advertisement_callbacks():
    """Capture the coordinator's Bluetooth advertisement callback."""
    callbacks = []

    def register(hass, callback, matcher, mode):
        callbacks.append((callback, matcher))
        return lambda: callbacks.remove((callback, matcher))

    with patch(
        "custom_components.aquael_heater.coordinator.bluetooth.async_register_callback",
        side_effect=register,
    ):
        yield callbacks


@pytest.fixture
def config_entry(hass) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Flow Heater BT",
        unique_id=ADDRESS,
        data={CONF_ADDRESS: ADDRESS},
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
def mock_client():
    """Patch the BLE client used by the coordinator."""
    with patch(
        "custom_components.aquael_heater.coordinator.AquaelBluetoothClient",
        autospec=True,
    ) as client_class:
        client = client_class.return_value
        client.read_state = AsyncMock(return_value=dict(SAMPLE_STATE))
        client.read_status_json = AsyncMock(return_value='{"mac": "AA:BB:CC:DD:EE:FF", "t": 25.2}')
        client.connections_opened = 1
        client.summary_mode = "active"
        client.read_summary_comparison = AsyncMock(return_value={"available": True, "mismatches": []})
        yield client
