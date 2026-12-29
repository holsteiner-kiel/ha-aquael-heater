from __future__ import annotations

from collections.abc import Callable

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import AquaelDataUpdateCoordinator


@callback
def async_add_when_reported(
    entry, key: str, async_add_entities, create: Callable[[], AquaelEntity],
) -> None:
    """Add an entity once the heater has reported the optional setting it needs."""
    coordinator: AquaelDataUpdateCoordinator = entry.runtime_data
    added = False

    @callback
    def check() -> None:
        nonlocal added
        if added or (coordinator.data or {}).get(key) is None:
            return
        added = True
        async_add_entities([create()])

    check()
    if not added:
        entry.async_on_unload(coordinator.async_add_listener(check))


class AquaelEntity(CoordinatorEntity[AquaelDataUpdateCoordinator]):
    """Base class for Aquael entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: AquaelDataUpdateCoordinator, entry, key: str) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._key = key
        self._attr_unique_id = f"{entry.unique_id}_{key}"

    @property
    def available(self) -> bool:
        """Return availability based on fresh coordinator data."""
        return self.coordinator.data is not None and not self.coordinator.data_is_stale

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.unique_id)},
            name=self.coordinator.device_name,
            manufacturer=MANUFACTURER,
            model=self.coordinator.model,
        )
