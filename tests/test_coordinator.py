"""Failure handling: backoff, stale data and the repair issue."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.helpers import issue_registry as ir

from custom_components.aquael_heater import coordinator as coordinator_module
from custom_components.aquael_heater.const import DOMAIN

from .conftest import SAMPLE_STATE


async def make_coordinator(hass, config_entry, mock_client):
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry.runtime_data


async def test_short_outage_keeps_last_state_without_issue(hass, config_entry, mock_client):
    coordinator = await make_coordinator(hass, config_entry, mock_client)
    mock_client.read_state.side_effect = TimeoutError("gone")
    with patch.object(coordinator_module.asyncio, "sleep"):
        data = await coordinator._async_update_data()

    assert data == SAMPLE_STATE
    assert not coordinator.data_is_stale
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"{config_entry.entry_id}_ble_unavailable") is None


async def test_backoff_skips_reads_until_retry_time(hass, config_entry, mock_client):
    coordinator = await make_coordinator(hass, config_entry, mock_client)
    mock_client.read_state.side_effect = TimeoutError("gone")
    with patch.object(coordinator_module.asyncio, "sleep"):
        await coordinator._async_update_data()
    calls = mock_client.read_state.await_count
    await coordinator._async_update_data()
    assert mock_client.read_state.await_count == calls


async def test_stale_data_raises_repair_issue_and_recovery_clears_it(hass, config_entry, mock_client):
    coordinator = await make_coordinator(hass, config_entry, mock_client)
    mock_client.read_state.side_effect = TimeoutError("gone")
    coordinator._last_successful_update -= coordinator_module.STALE_DATA_TIMEOUT_SECONDS + 1
    with patch.object(coordinator_module.asyncio, "sleep"):
        await coordinator._async_update_data()

    issue_id = f"{config_entry.entry_id}_ble_unavailable"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None

    mock_client.read_state.side_effect = None
    coordinator._next_ble_retry_at = 0
    await coordinator._async_update_data()
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_advertisement_ends_cooldown_early(hass, config_entry, mock_client, advertisement_callbacks):
    coordinator = await make_coordinator(hass, config_entry, mock_client)
    (callback, matcher), = advertisement_callbacks
    assert matcher["address"] == "AA:BB:CC:DD:EE:FF"

    mock_client.read_state.side_effect = TimeoutError("gone")
    with patch.object(coordinator_module.asyncio, "sleep"):
        await coordinator._async_update_data()
    assert coordinator._next_ble_retry_at > 0

    mock_client.read_state.side_effect = None
    calls = mock_client.read_state.await_count
    with patch.object(coordinator, "async_request_refresh") as refresh:
        callback(None, None)
        await hass.async_block_till_done()
    assert coordinator._next_ble_retry_at == 0
    refresh.assert_called_once()
    assert mock_client.read_state.await_count == calls


async def test_advertisement_outside_cooldown_is_ignored(hass, config_entry, mock_client, advertisement_callbacks):
    coordinator = await make_coordinator(hass, config_entry, mock_client)
    (callback, _), = advertisement_callbacks
    with patch.object(coordinator, "async_request_refresh") as refresh:
        callback(None, None)
    refresh.assert_not_called()


async def test_unload_closes_connection_and_stops_tracking(hass, config_entry, mock_client, advertisement_callbacks):
    await make_coordinator(hass, config_entry, mock_client)
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    mock_client.disconnect.assert_awaited()
    assert advertisement_callbacks == []
