"""Setup, entities and unload with a mocked BLE client."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er

from .conftest import SAMPLE_STATE


async def setup(hass, config_entry):
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


def entity_id(hass, platform, key):
    registry = er.async_get(hass)
    return registry.async_get_entity_id(platform, "aquael_heater", f"AA:BB:CC:DD:EE:FF_{key}")


async def test_setup_creates_entities_and_unloads(hass, config_entry, mock_client):
    await setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED
    assert config_entry.runtime_data.data == SAMPLE_STATE

    climate = hass.states.get(entity_id(hass, "climate", "climate"))
    assert climate.state == "heat"
    assert climate.attributes["current_temperature"] == 25.2
    assert climate.attributes["temperature"] == 25.5

    assert hass.states.get(entity_id(hass, "select", "mode")).state == "day_night"
    assert hass.states.get(entity_id(hass, "number", "max_power")).state == "200.0"
    assert hass.states.get(entity_id(hass, "time", "sunset")).state == "21:30:00"
    assert hass.states.get(entity_id(hass, "binary_sensor", "connectivity")).state == "on"

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_succeeds_while_heater_is_offline(hass, config_entry, mock_client):
    """The connectivity sensor must exist even if the first read fails."""
    mock_client.read_state.side_effect = TimeoutError("not reachable")
    await setup(hass, config_entry)

    assert config_entry.state is ConfigEntryState.LOADED
    assert hass.states.get(entity_id(hass, "binary_sensor", "connectivity")).state == "off"
    assert hass.states.get(entity_id(hass, "climate", "climate")).state == "unavailable"


async def test_set_temperature_writes_and_verifies(hass, config_entry, mock_client):
    await setup(hass, config_entry)

    async def write(value):
        mock_client.read_state.return_value = {**SAMPLE_STATE, "day_or_fixed_temp_c": value}

    mock_client.set_target_temperature.side_effect = write
    climate = entity_id(hass, "climate", "climate")
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": climate, "temperature": 27.0}, blocking=True,
    )
    mock_client.set_target_temperature.assert_awaited_once_with(27.0)
    assert hass.states.get(climate).attributes["temperature"] == 27.0


async def test_diagnostics_do_not_expose_address(hass, config_entry, mock_client):
    from custom_components.aquael_heater.diagnostics import async_get_config_entry_diagnostics

    await setup(hass, config_entry)
    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert "AA:BB" not in str(diagnostics)
    assert diagnostics["entry"]["address_configured"] is True
    assert diagnostics["status_characteristic"] == {"raw": '{"mac": "**REDACTED**", "t": 25.2}', "error": None}
    assert diagnostics["state"]["mode"] == "day_night"
    assert diagnostics["summary_reads"] == {"mode": "active", "available": True, "mismatches": []}


async def test_diagnostics_survive_status_read_failure(hass, config_entry, mock_client):
    from custom_components.aquael_heater.diagnostics import async_get_config_entry_diagnostics

    await setup(hass, config_entry)
    mock_client.read_status_json.side_effect = TimeoutError
    mock_client.read_summary_comparison.side_effect = TimeoutError
    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diagnostics["status_characteristic"] == {"raw": None, "error": "TimeoutError"}
    assert diagnostics["summary_reads"] == {"mode": "active", "error": "TimeoutError"}


async def test_existing_flow_entry_keeps_device_name_and_model(hass, config_entry, mock_client):
    """Entries from before Ultra support have no model and must stay unchanged."""
    from homeassistant.helpers import device_registry as dr

    await setup(hass, config_entry)
    device = dr.async_get(hass).async_get_device(identifiers={("aquael_heater", "AA:BB:CC:DD:EE:FF")})
    assert device.name == "Aquael Flow Heater BT"
    assert device.model == "Flow Heater BT"


async def test_ultra_entry_uses_ultra_model(hass, mock_client):
    from homeassistant.helpers import device_registry as dr
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain="aquael_heater", title="Ultra Heater BT", unique_id="11:22:33:44:55:66",
        data={"address": "11:22:33:44:55:66", "model": "Ultra Heater BT"},
    )
    entry.add_to_hass(hass)
    await setup(hass, entry)
    assert entry.runtime_data.client is mock_client
    from custom_components.aquael_heater import coordinator as coordinator_module
    assert coordinator_module.AquaelBluetoothClient.call_args.args[2] == "Ultra Heater BT"
    device = dr.async_get(hass).async_get_device(identifiers={("aquael_heater", "11:22:33:44:55:66")})
    assert device.name == "Aquael Ultra Heater BT"
    assert device.model == "Ultra Heater BT"
