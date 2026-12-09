from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import MODES
from . import AquaelConfigEntry
from .entity import AquaelEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AquaelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([AquaelModeSelect(coordinator, entry)])


class AquaelModeSelect(AquaelEntity, SelectEntity):
    """Mode select for Aquael Flow Heater BT."""

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "mode")
        self._attr_translation_key = "mode"
        self._attr_options = list(MODES)
        self._attr_entity_category = EntityCategory.CONFIG
        self._attr_icon = "mdi:tune"

    @property
    def current_option(self) -> str | None:
        mode = self.coordinator.data.get("mode")
        if mode in MODES:
            return mode
        return None

    async def async_select_option(self, option: str) -> None:
        if option not in MODES:
            return

        await self.coordinator.async_write_and_refresh(
            lambda: self.coordinator.client.set_mode(option),
            expected_key="mode",
            expected_value=option,
        )
