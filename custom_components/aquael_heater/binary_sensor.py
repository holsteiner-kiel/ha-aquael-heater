from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import AquaelConfigEntry
from .entity import AquaelEntity

# Read-only, updated by the coordinator.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AquaelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([AquaelConnectivitySensor(coordinator, entry)])


class AquaelConnectivitySensor(AquaelEntity, BinarySensorEntity):
    """Whether the heater recently responded to a Bluetooth read."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "connectivity"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "connectivity")

    @property
    def available(self) -> bool:
        """Keep monitoring visible even when all heater control entities are stale."""
        return True

    @property
    def is_on(self) -> bool:
        """On means successful BLE communication within the freshness threshold."""
        return self.coordinator.data is not None and not self.coordinator.data_is_stale
