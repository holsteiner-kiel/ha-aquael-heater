"""Config and options flow."""

from __future__ import annotations

import json
from pathlib import Path
import re
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.aquael_heater.const import CONF_ADDRESS, CONF_POLL_INTERVAL, DOMAIN

from .conftest import ADDRESS

COMPONENT = Path(__file__).parent.parent / "custom_components" / DOMAIN


def service_info(name="Flow Heater BT", address=ADDRESS):
    info = MagicMock()
    info.name = name
    info.address = address
    return info


def patch_setup():
    return patch("custom_components.aquael_heater.async_setup_entry", AsyncMock(return_value=True))


async def test_bluetooth_discovery_shows_confirmation(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_BLUETOOTH}, data=service_info(),
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "bluetooth_confirm"
    assert result["description_placeholders"] == {"name": "Flow Heater BT", "address": ADDRESS}

    with patch_setup():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_ADDRESS: ADDRESS}
    assert result["result"].unique_id == ADDRESS


async def test_bluetooth_discovery_aborts_when_configured(hass, config_entry):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_BLUETOOTH}, data=service_info(),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_user_flow_falls_back_to_manual_entry(hass):
    with patch("custom_components.aquael_heater.config_flow.bluetooth.async_discovered_service_info", return_value=[]):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["step_id"] == "manual"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_ADDRESS: "not-a-mac"})
    assert result["errors"] == {CONF_ADDRESS: "invalid_address"}

    with patch_setup():
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ADDRESS: ADDRESS.lower()},
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_ADDRESS: ADDRESS}


async def test_user_flow_lists_discovered_devices(hass):
    with patch("custom_components.aquael_heater.config_flow.bluetooth.async_discovered_service_info",
               return_value=[service_info(), service_info(name="Other device", address="11:22:33:44:55:66")]):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["step_id"] == "user"
    with patch_setup():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"device": ADDRESS})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_options_flow_sets_poll_interval(hass, config_entry):
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["step_id"] == "init"
    with patch_setup():
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_POLL_INTERVAL: 60},
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options == {CONF_POLL_INTERVAL: 60}


def test_every_flow_step_has_translations():
    """Regression: the bluetooth_confirm dialog was shown without any text."""
    source = (COMPONENT / "config_flow.py").read_text()
    steps = set(re.findall(r'step_id="(\w+)"', source))
    for path in [COMPONENT / "strings.json", *sorted((COMPONENT / "translations").glob("*.json"))]:
        data = json.loads(path.read_text())
        config_steps = set(data["config"]["step"])
        option_steps = set(data["options"]["step"])
        assert steps <= config_steps | option_steps, (path.name, steps - config_steps - option_steps)
        assert data["config"].get("flow_title"), path.name
        assert "description" in data["config"]["step"]["bluetooth_confirm"], path.name
