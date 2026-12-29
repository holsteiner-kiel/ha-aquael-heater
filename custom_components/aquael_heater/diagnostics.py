from __future__ import annotations

import re
from typing import Any

from homeassistant.core import HomeAssistant

from . import AquaelConfigEntry
from .const import CONF_ADDRESS

_MAC = re.compile(r"(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}")


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: AquaelConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data

    # The status characteristic is not decoded yet; include it raw so its
    # format can be evaluated as a single-read replacement for the 11 reads.
    try:
        status_json: str | None = _MAC.sub("**REDACTED**", await coordinator.client.read_status_json())
        status_error = None
    except Exception as err:  # noqa: BLE001 - diagnostics must never fail
        status_json = None
        status_error = type(err).__name__

    # Values read individually and via the summary characteristics, side by side.
    summary_mode = coordinator.client.summary_mode
    try:
        comparison = await coordinator.client.read_summary_comparison()
    except Exception as err:  # noqa: BLE001 - diagnostics must never fail
        comparison = {"error": type(err).__name__}

    return {
        "entry": {
            "title": entry.title,
            "address_configured": bool(entry.data.get(CONF_ADDRESS)),
            "options": dict(entry.options),
        },
        "state": coordinator.data or {},
        "data_is_stale": coordinator.data_is_stale,
        "ble_connections_opened": coordinator.client.connections_opened,
        "status_characteristic": {"raw": status_json, "error": status_error},
        "summary_reads": {"mode": summary_mode, **comparison},
    }
