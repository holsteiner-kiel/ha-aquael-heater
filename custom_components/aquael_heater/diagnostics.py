from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import AquaelConfigEntry
from .const import CONF_ADDRESS


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: AquaelConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data

    return {
        "entry": {
            "title": entry.title,
            "address_configured": bool(entry.data.get(CONF_ADDRESS)),
        },
        "last_state_keys": sorted(coordinator.data.keys()) if coordinator.data else [],
    }
