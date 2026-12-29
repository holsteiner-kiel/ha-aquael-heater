from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DISPLAY_UNITS, MODES
from . import AquaelConfigEntry
from .entity import AquaelEntity, async_add_when_reported


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AquaelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([AquaelModeSelect(coordinator, entry)])
    async_add_when_reported(
        entry, "display_unit", async_add_entities,
        lambda: AquaelDisplayUnitSelect(coordinator, entry),
    )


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


class AquaelDisplayUnitSelect(AquaelEntity, SelectEntity):
    """Temperature unit shown on the heater itself."""

    _attr_translation_key = "display_unit"
    _attr_options = list(DISPLAY_UNITS)
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:thermometer-lines"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "display_unit")

    @property
    def current_option(self) -> str | None:
        return self.coordinator.data.get("display_unit")

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_write_and_refresh(
            lambda: self.coordinator.client.set_display_unit(option),
            expected_key="display_unit",
            expected_value=option,
        )
