from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.components import bluetooth
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.helpers import selector

from .const import (
    CONF_ADDRESS,
    CONF_MODEL,
    CONF_POLL_INTERVAL,
    DEFAULT_NAME,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    MAX_POLL_INTERVAL,
    MIN_POLL_INTERVAL,
    MODEL_FLOW,
    SUPPORTED_MODELS,
    POLL_INTERVAL_STEP,
)

ADDRESS_RE = re.compile(r"^[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}$")
MANUAL_ENTRY = "__manual__"


def normalize_address(address: str) -> str:
    return address.strip().upper()


def is_aquael_heater(service_info: BluetoothServiceInfoBleak) -> bool:
    return (service_info.name or "") in SUPPORTED_MODELS


def get_device_model(service_info: BluetoothServiceInfoBleak) -> str:
    """The advertised local name identifies the heater model."""
    name = service_info.name or ""
    return name if name in SUPPORTED_MODELS else MODEL_FLOW


class AquaelConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle an Aquael Heater config flow."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovered_devices: dict[str, BluetoothServiceInfoBleak] = {}
        self._discovery_info: BluetoothServiceInfoBleak | None = None

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> AquaelOptionsFlowHandler:
        return AquaelOptionsFlowHandler()

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> config_entries.ConfigFlowResult:
        address = normalize_address(discovery_info.address)

        await self.async_set_unique_id(address)
        self._abort_if_unique_id_configured()

        self._discovery_info = discovery_info
        self.context["title_placeholders"] = {
            "name": discovery_info.name or DEFAULT_NAME,
        }

        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        if self._discovery_info is None:
            return await self.async_step_user()

        address = normalize_address(self._discovery_info.address)
        name = self._discovery_info.name or DEFAULT_NAME

        if user_input is not None:
            return self.async_create_entry(
                title=name,
                data={
                    CONF_ADDRESS: address,
                    CONF_MODEL: get_device_model(self._discovery_info),
                },
            )

        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={
                "name": name,
                "address": address,
            },
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        if user_input is not None:
            selected = user_input["device"]
            if selected == MANUAL_ENTRY:
                return await self.async_step_manual()

            discovery_info = self._discovered_devices[selected]
            address = normalize_address(discovery_info.address)

            await self.async_set_unique_id(address)
            self._abort_if_unique_id_configured()

            return self.async_create_entry(
                title=discovery_info.name or DEFAULT_NAME,
                data={
                    CONF_ADDRESS: address,
                    CONF_MODEL: get_device_model(discovery_info),
                },
            )

        await self._async_refresh_discovered_devices()

        if not self._discovered_devices:
            return await self.async_step_manual()

        options: list[selector.SelectOptionDict] = []
        for address, service_info in sorted(self._discovered_devices.items()):
            name = service_info.name or DEFAULT_NAME
            options.append(
                selector.SelectOptionDict(
                    value=address,
                    label=f"{name} ({address})",
                )
            )

        options.append(
            selector.SelectOptionDict(
                value=MANUAL_ENTRY,
                label="Enter BLE address manually",
            )
        )

        schema = vol.Schema(
            {
                vol.Required("device"): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=options)
                ),
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=schema,
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            address = normalize_address(user_input[CONF_ADDRESS])

            if not ADDRESS_RE.match(address):
                errors[CONF_ADDRESS] = "invalid_address"
            else:
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()

                model = user_input.get(CONF_MODEL, MODEL_FLOW)
                return self.async_create_entry(
                    title=model,
                    data={CONF_ADDRESS: address, CONF_MODEL: model},
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_ADDRESS): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT)
                ),
                vol.Required(CONF_MODEL, default=MODEL_FLOW): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=list(SUPPORTED_MODELS),
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )

        return self.async_show_form(
            step_id="manual",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Correct the heater model; the address identifies the entry and stays."""
        entry = self._get_reconfigure_entry()

        if user_input is not None:
            return self.async_update_reload_and_abort(
                entry, data_updates={CONF_MODEL: user_input[CONF_MODEL]}
            )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_MODEL, default=entry.data.get(CONF_MODEL, MODEL_FLOW)
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=list(SUPPORTED_MODELS),
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=schema,
            description_placeholders={"address": entry.data[CONF_ADDRESS]},
        )

    async def _async_refresh_discovered_devices(self) -> None:
        # HA keeps scanning continuously; the advertisements it has seen are enough.
        self._discovered_devices = {
            normalize_address(service_info.address): service_info
            for service_info in bluetooth.async_discovered_service_info(
                self.hass,
                connectable=True,
            )
            if is_aquael_heater(service_info)
        }


class AquaelOptionsFlowHandler(config_entries.OptionsFlow):
    """Handle Aquael Heater options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current_interval = int(
            self.config_entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
        )

        schema = vol.Schema(
            {
                vol.Required(CONF_POLL_INTERVAL, default=current_interval): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=MIN_POLL_INTERVAL,
                        max=MAX_POLL_INTERVAL,
                        step=POLL_INTERVAL_STEP,
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="s",
                    )
                )
            }
        )

        return self.async_show_form(
            step_id="init",
            data_schema=schema,
        )
