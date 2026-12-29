from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta
import logging
import time
from typing import Any

from bleak.exc import BleakError

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .ble import AquaelBluetoothClient, AquaelBluetoothError
from .const import (
    CONF_ADDRESS,
    CONF_MODEL,
    CONF_POLL_INTERVAL,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    MODEL_FLOW,
)

_LOGGER = logging.getLogger(__name__)

BLE_READ_ATTEMPTS = 2
BLE_RETRY_DELAY_SECONDS = 2
BLE_FAILURE_BACKOFF_SECONDS = (120, 300, 600)
WRITE_REFRESH_ATTEMPTS = 3
WRITE_REFRESH_RETRY_DELAY_SECONDS = 1
STALE_DATA_TIMEOUT_SECONDS = 5 * 60
BLE_UNAVAILABLE_ISSUE_ID = "ble_unavailable"


class AquaelDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator for Aquael Flow Heater BT."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        # Entries created before Ultra support have no model: they are Flow heaters.
        self.model = entry.data.get(CONF_MODEL, MODEL_FLOW)
        self.device_name = f"Aquael {self.model}"
        self.client = AquaelBluetoothClient(hass, entry.data[CONF_ADDRESS], self.model)
        self._last_successful_update: float | None = None
        self._failed_update_cycles = 0
        self._next_ble_retry_at = 0.0
        poll_interval = int(entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL))

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=poll_interval),
        )

    @callback
    def async_start_advertisement_tracking(self) -> None:
        """Retry immediately when the heater advertises again during a cooldown."""
        self.config_entry.async_on_unload(
            bluetooth.async_register_callback(
                self.hass,
                self._async_on_advertisement,
                bluetooth.BluetoothCallbackMatcher(
                    address=self.config_entry.data[CONF_ADDRESS], connectable=True,
                ),
                bluetooth.BluetoothScanningMode.PASSIVE,
            )
        )

    @callback
    def _async_on_advertisement(
        self,
        service_info: bluetooth.BluetoothServiceInfoBleak,
        change: bluetooth.BluetoothChange,
    ) -> None:
        if time.monotonic() >= self._next_ble_retry_at:
            return
        _LOGGER.debug("%s advertises again; ending retry cooldown early", self.device_name)
        self._next_ble_retry_at = 0.0
        self.hass.async_create_task(self.async_request_refresh())

    async def async_shutdown(self) -> None:
        await super().async_shutdown()
        await self.client.disconnect()

    @property
    def data_is_stale(self) -> bool:
        """Return True when the last successful BLE read is too old."""
        if self._last_successful_update is None:
            return True
        return time.monotonic() - self._last_successful_update > STALE_DATA_TIMEOUT_SECONDS

    async def _async_update_data(self) -> dict[str, Any]:
        # Avoid hammering a heater that has stopped advertising over Bluetooth.
        if time.monotonic() < self._next_ble_retry_at:
            # Return an empty snapshot during initial startup so the diagnostic
            # connectivity entity can be created even while BLE is offline.
            return self.data if self.data is not None else {}

        last_error: Exception | None = None

        for attempt in range(1, BLE_READ_ATTEMPTS + 1):
            try:
                data = await self.client.read_state()
            except Exception as err:  # noqa: BLE001
                last_error = err
                _LOGGER.debug(
                    "Failed to update %s on attempt %s/%s: %s",
                    self.device_name,
                    attempt,
                    BLE_READ_ATTEMPTS,
                    err,
                )

                if attempt < BLE_READ_ATTEMPTS:
                    await asyncio.sleep(BLE_RETRY_DELAY_SECONDS)
                continue

            self._mark_successful_update()
            return data

        self._failed_update_cycles += 1
        backoff = BLE_FAILURE_BACKOFF_SECONDS[
            min(self._failed_update_cycles - 1, len(BLE_FAILURE_BACKOFF_SECONDS) - 1)
        ]
        self._next_ble_retry_at = time.monotonic() + backoff
        if self._failed_update_cycles == 1:
            _LOGGER.warning(
                "%s Bluetooth communication failed; retrying in %ss: %s",
                self.device_name,
                backoff,
                last_error,
            )
        else:
            _LOGGER.debug(
                "%s still unreachable (failure cycle %s, retry in %ss): %s",
                self.device_name,
                self._failed_update_cycles,
                backoff,
                last_error,
            )

        if self.data and not self.data_is_stale:
            _LOGGER.debug(
                "Keeping last known %s state after temporary BLE failure: %s",
                self.device_name,
                last_error,
            )
            return self.data

        self._async_create_ble_unavailable_issue(last_error)

        if self.data:
            _LOGGER.debug(
                "%s data is stale after repeated BLE failures: %s",
                self.device_name,
                last_error,
            )
            return self.data

        # Do not fail config entry's first refresh: otherwise HA never forwards
        # the entity platforms and the connectivity sensor is not registered.
        # Other entities remain unavailable because no valid state was read.
        return {}

    async def async_write_and_refresh(
        self,
        write_call: Callable[[], Awaitable[None]],
        *,
        expected_key: str | None = None,
        expected_value: Any | None = None,
        tolerance: float | None = None,
    ) -> None:
        """Write a value to the heater and refresh state directly afterwards."""
        try:
            await write_call()
        except (AquaelBluetoothError, BleakError, TimeoutError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="write_failed",
                translation_placeholders={
                    "device": self.device_name,
                    "error": str(err) or type(err).__name__,
                },
            ) from err

        last_error: Exception | None = None
        latest_data: dict[str, Any] | None = None

        for attempt in range(1, WRITE_REFRESH_ATTEMPTS + 1):
            try:
                latest_data = await self.client.read_state()
            except Exception as err:  # noqa: BLE001
                last_error = err
                _LOGGER.warning(
                    "Failed to refresh %s after write on attempt %s/%s: %s",
                    self.device_name,
                    attempt,
                    WRITE_REFRESH_ATTEMPTS,
                    err,
                )
            else:
                self._mark_successful_update()
                self.async_set_updated_data(latest_data)

                if expected_key is None or self._matches_expected_value(
                    latest_data.get(expected_key),
                    expected_value,
                    tolerance,
                ):
                    return

                _LOGGER.debug(
                    "%s write verification pending for %s: expected %r, got %r",
                    self.device_name,
                    expected_key,
                    expected_value,
                    latest_data.get(expected_key),
                )

            if attempt < WRITE_REFRESH_ATTEMPTS:
                await asyncio.sleep(WRITE_REFRESH_RETRY_DELAY_SECONDS)

        if latest_data is not None:
            _LOGGER.warning(
                "%s write did not verify after %s refresh attempts for %s: expected %r, got %r",
                self.device_name,
                WRITE_REFRESH_ATTEMPTS,
                expected_key,
                expected_value,
                latest_data.get(expected_key) if expected_key else None,
            )
            return

        self._async_create_ble_unavailable_issue(last_error)
        await self.async_request_refresh()

    @staticmethod
    def _matches_expected_value(
        actual: Any,
        expected: Any,
        tolerance: float | None,
    ) -> bool:
        """Return True when an actual value matches the expected value."""
        if expected is None:
            return actual is None

        if tolerance is not None:
            try:
                return abs(float(actual) - float(expected)) <= tolerance
            except (TypeError, ValueError):
                return False

        return actual == expected

    def _mark_successful_update(self) -> None:
        """Record successful communication and clear any stale repair issue."""
        self._last_successful_update = time.monotonic()
        if self._failed_update_cycles:
            _LOGGER.info("%s Bluetooth communication recovered", self.device_name)
        self._failed_update_cycles = 0
        self._next_ble_retry_at = 0.0
        self._async_delete_ble_unavailable_issue()

    def _async_create_ble_unavailable_issue(self, error: Exception | None) -> None:
        """Create a Home Assistant repair issue for persistent BLE failures."""
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            f"{self.entry.entry_id}_{BLE_UNAVAILABLE_ISSUE_ID}",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=BLE_UNAVAILABLE_ISSUE_ID,
            translation_placeholders={
                "device": self.device_name,
                "error": str(error) if error else "unknown error",
            },
        )

    def _async_delete_ble_unavailable_issue(self) -> None:
        """Delete the BLE repair issue when communication works again."""
        ir.async_delete_issue(
            self.hass,
            DOMAIN,
            f"{self.entry.entry_id}_{BLE_UNAVAILABLE_ISSUE_ID}",
        )
