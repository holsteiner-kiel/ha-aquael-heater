from __future__ import annotations

from typing import Any

from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACMode
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import MAX_TEMP_C, MIN_TEMP_C, TEMP_STEP
from . import AquaelConfigEntry
from .entity import AquaelEntity

# All writes share one Bluetooth connection.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AquaelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([AquaelHeaterClimate(coordinator, entry)])


# Home Assistant 2026.11 renamed the temperature properties to native_*; the
# old names log a deprecation warning there and stop working in 2027.11.
_HAS_NATIVE_TEMPERATURES = hasattr(ClimateEntity, "native_current_temperature")


class AquaelHeaterClimate(AquaelEntity, ClimateEntity):
    """Climate entity for Aquael Flow Heater BT."""

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "climate")
        self._attr_name = None
        self._attr_translation_key = "heater"
        if _HAS_NATIVE_TEMPERATURES:
            self._attr_native_temperature_unit = UnitOfTemperature.CELSIUS
        else:
            self._attr_temperature_unit = UnitOfTemperature.CELSIUS
        self._attr_min_temp = MIN_TEMP_C
        self._attr_max_temp = MAX_TEMP_C
        self._attr_target_temperature_step = TEMP_STEP
        self._attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
        self._attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT]

    @property
    def native_current_temperature(self) -> float | None:
        return self.coordinator.data.get("current_temp_corrected_c")

    @property
    def native_target_temperature(self) -> float | None:
        return self.coordinator.data.get("day_or_fixed_temp_c")

    if not _HAS_NATIVE_TEMPERATURES:
        # Home Assistant before 2026.11 only reads the old property names.
        current_temperature = native_current_temperature
        target_temperature = native_target_temperature

    @property
    def hvac_mode(self) -> HVACMode:
        return HVACMode.HEAT if self.coordinator.data.get("enabled") else HVACMode.OFF

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return

        target_temperature = float(temperature)
        await self.coordinator.async_write_and_refresh(
            lambda: self.coordinator.client.set_target_temperature(target_temperature),
            expected_key="day_or_fixed_temp_c",
            expected_value=target_temperature,
            tolerance=0.05,
        )

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.HEAT:
            enabled = True
        elif hvac_mode == HVACMode.OFF:
            enabled = False
        else:
            return

        await self.coordinator.async_write_and_refresh(
            lambda: self.coordinator.client.set_enabled(enabled),
            expected_key="enabled",
            expected_value=enabled,
        )
