from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import PLATFORMS
from .coordinator import AquaelDataUpdateCoordinator

type AquaelConfigEntry = ConfigEntry[AquaelDataUpdateCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: AquaelConfigEntry) -> bool:
    coordinator = AquaelDataUpdateCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    coordinator.async_start_advertisement_tracking()
    entry.runtime_data = coordinator

    entry.async_on_unload(entry.add_update_listener(async_reload_entry))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AquaelConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_reload_entry(hass: HomeAssistant, entry: AquaelConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
