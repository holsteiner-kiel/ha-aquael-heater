from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import AquaelConfigEntry
from .ble import AquaelBluetoothClient
from .entity import AquaelEntity, async_add_when_reported

# All writes share one Bluetooth connection.
PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class AquaelSwitchEntityDescription(SwitchEntityDescription):
    setter: Callable[[AquaelBluetoothClient, bool], Awaitable[None]]


# The keys match the coordinator data. Both are settings, not live alarm states.
SWITCHES: tuple[AquaelSwitchEntityDescription, ...] = (
    AquaelSwitchEntityDescription(
        key="alarm",
        translation_key="alarm",
        entity_category=EntityCategory.CONFIG,
        setter=lambda client, enabled: client.set_alarm(enabled),
    ),
    AquaelSwitchEntityDescription(
        key="sound",
        translation_key="sound",
        entity_category=EntityCategory.CONFIG,
        setter=lambda client, enabled: client.set_sound(enabled),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AquaelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    for description in SWITCHES:
        async_add_when_reported(
            entry, description.key, async_add_entities,
            lambda description=description: AquaelSwitch(coordinator, entry, description),
        )


class AquaelSwitch(AquaelEntity, SwitchEntity):
    entity_description: AquaelSwitchEntityDescription

    def __init__(self, coordinator, entry, description: AquaelSwitchEntityDescription) -> None:
        super().__init__(coordinator, entry, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.get(self.entity_description.key)

    async def _async_set(self, enabled: bool) -> None:
        await self.coordinator.async_write_and_refresh(
            lambda: self.entity_description.setter(self.coordinator.client, enabled),
            expected_key=self.entity_description.key,
            expected_value=enabled,
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set(False)
