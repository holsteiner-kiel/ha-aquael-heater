"""One BLE connection per burst of operations, closed after a short idle time."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.aquael_heater import ble

from .conftest import ADDRESS


def gatt_client(model=ble.MODEL_FLOW, reads=None):
    client = MagicMock()
    client.is_connected = True
    uuids = ble.UUIDS_BY_MODEL[model]
    payloads = {
        uuids["ENABLED"]: b"\x01",
        uuids["MODE"]: b"\x00",
        uuids["STATUS_JSON"]: b'{"t": 25.2}',
    }

    async def read(uuid):
        if reads is not None:
            reads.append(uuid)
        return payloads.get(uuid, (0).to_bytes(4, "little"))

    client.read_gatt_char = AsyncMock(side_effect=read)
    client.write_gatt_char = AsyncMock()
    client.disconnect = AsyncMock(side_effect=lambda: setattr(client, "is_connected", False))
    return client


@pytest.fixture
def connect():
    with patch.object(ble.bluetooth, "async_ble_device_from_address", return_value=MagicMock()), \
         patch.object(ble, "establish_connection", AsyncMock(side_effect=lambda *a, **kw: gatt_client())) as connect:
        yield connect


async def test_write_and_verification_share_one_connection(hass, connect):
    client = ble.AquaelBluetoothClient(hass, ADDRESS)
    await client.set_target_temperature(26.0)
    for _ in range(3):
        await client.read_state()

    assert connect.await_count == 1
    assert client.connections_opened == 1
    await client.disconnect()


async def test_idle_connection_is_closed(hass, connect, monkeypatch):
    monkeypatch.setattr(ble, "IDLE_DISCONNECT_SECONDS", 0.01)
    client = ble.AquaelBluetoothClient(hass, ADDRESS)
    await client.read_state()
    gatt = client._client

    await asyncio.sleep(0.05)
    await hass.async_block_till_done()

    gatt.disconnect.assert_awaited_once()
    assert client._client is None
    await client.read_state()
    assert connect.await_count == 2
    await client.disconnect()


async def test_failed_operation_drops_connection(hass, connect):
    client = ble.AquaelBluetoothClient(hass, ADDRESS)
    await client.read_state()
    gatt = client._client
    gatt.write_gatt_char.side_effect = TimeoutError

    with pytest.raises(TimeoutError):
        await client.set_enabled(False)

    gatt.disconnect.assert_awaited_once()
    assert client._client is None


async def test_device_not_found(hass):
    with patch.object(ble.bluetooth, "async_ble_device_from_address", return_value=None):
        client = ble.AquaelBluetoothClient(hass, ADDRESS)
        with pytest.raises(ble.AquaelDeviceNotFoundError):
            await client.read_state()


async def test_status_json_is_decoded(hass, connect):
    client = ble.AquaelBluetoothClient(hass, ADDRESS)
    assert await client.read_status_json() == '{"t": 25.2}'
    await client.disconnect()


async def test_ultra_heater_uses_its_own_characteristics(hass):
    reads = []
    gatt = gatt_client(ble.MODEL_ULTRA, reads)
    with patch.object(ble.bluetooth, "async_ble_device_from_address", return_value=MagicMock()), \
         patch.object(ble, "establish_connection", AsyncMock(return_value=gatt)):
        client = ble.AquaelBluetoothClient(hass, ADDRESS, ble.MODEL_ULTRA)
        state = await client.read_state()
        await client.set_target_temperature(26.0)
        await client.disconnect()

    assert state["enabled"] is True
    assert reads and all(uuid.startswith("b4a") for uuid in reads)
    written_uuid = gatt.write_gatt_char.await_args.args[0]
    assert written_uuid == ble.UUIDS_BY_MODEL[ble.MODEL_ULTRA]["DAY_OR_FIXED_TEMP"]


def test_models_cover_the_same_characteristics():
    flow, ultra = (ble.UUIDS_BY_MODEL[m] for m in (ble.MODEL_FLOW, ble.MODEL_ULTRA))
    assert flow.keys() == ultra.keys()
    assert not set(flow.values()) & set(ultra.values())


def test_unknown_model_is_rejected(hass):
    with pytest.raises(ValueError):
        ble.AquaelBluetoothClient(hass, ADDRESS, "Some Other Heater")
