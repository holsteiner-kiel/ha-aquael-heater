# Changelog

## 0.5.0b4 (test release)

### Added
- **Reconfigure** in the menu of the entry corrects the heater model without removing the integration.
- A failed setting change shows a readable, translated error.
- Categories and connectivity for the filters of the Home Assistant Marketplace.

### Changed
- Home Assistant 2025.3 is the minimum version. The integration already needed it, but 2025.2 was declared.
- Setting changes are sent to the heater one after another.

## 0.5.0b3 (test release)

### Changed
- The temperature calibration is an input field instead of a slider, so it is not changed by accident. A wrong calibration makes the heater heat to the wrong temperature.

## 0.5.0b2 (test release)

### Added
- Switches for the heating alarm and the sound, and a select for the temperature unit shown on the heater. Climate and number entities keep using the units configured in Home Assistant. The characteristics were documented by @maros22 in [aquael-ultramax-bt](https://github.com/maros22/aquael-ultramax-bt).
- These entities only appear if the heater provides the setting. They are read at startup, after a change and every 10 minutes, so changes made in the Aquael app can take that long to show up.

### Confirmed
- The summary reads from 0.5.0b1 work on a Flow Heater BT, including after a setting change.

## 0.5.0b1 (test release)

### Changed
- Polling needs 3 Bluetooth reads instead of 11: two summary characteristics deliver everything except the calibration. The layout was documented by @maros22 in [aquael-ultramax-bt](https://github.com/maros22/aquael-ultramax-bt).
- The summaries are only used after a cross-check against the individually read values, at startup and again after every setting change. If they are missing, invalid or contradictory, the integration keeps reading every value individually as before. This also covers the Ultra Heater, where the summaries are not confirmed yet.

### Diagnostics
- The diagnostics download shows the values read both ways side by side, and whether summary reads are active.

## 0.4.0

### Added
- Support for the **Aquael Ultra Heater (Pro) BT**, contributed and tested on real hardware by @gorylaliasgonzo-coder (#9): Bluetooth discovery, model-specific characteristics and model selection in manual setup. All existing entities and settings work on both models.

### Changed
- The heater model is stored with the config entry. Existing entries without a model keep working as Flow Heater BT; their device name, entity names and entity IDs are unchanged.
- Log messages and the Bluetooth repair issue name the actual heater model.

## 0.3.0

### Changed
- Bluetooth operations share one connection that stays open for 15 seconds after the last operation. A setting change and its verification now use a single connection instead of up to four, and the connection is still released between polls so it does not occupy a Bluetooth proxy slot.
- Connection retries pick the best currently reachable adapter or proxy.
- A failed operation closes the connection so the next attempt starts clean.
- When the heater advertises again during a retry cooldown, the integration reconnects immediately instead of waiting up to 10 minutes.
- Unloading the integration closes the Bluetooth connection right away.
- The thermostat uses the `native_current_temperature` / `native_target_temperature` properties introduced in Home Assistant 2026.11, which removes the deprecation warning logged there (the old names stop working in 2027.11). Older Home Assistant versions keep working.

### Diagnostics
- The diagnostics download now includes the current state, the number of Bluetooth connections opened and the raw content of the heater's status characteristic (addresses redacted). This helps evaluate whether that single read can replace the current eleven reads per poll.

## 0.2.3

### Fixed
- Manual setup via **Add integration** failed immediately: the flow called `bluetooth.async_request_active_scan`, which does not exist in Home Assistant. Discovered heaters are now listed from Home Assistant's ongoing Bluetooth scan.
- The Bluetooth discovery confirmation dialog had no text; it now shows the device name and address (English and German), and discovered devices get a proper title.
- A malformed on/off payload from the heater is reported as a read error instead of being misread.

### Changed
- Requires Home Assistant 2025.2 or newer.
- Uses `ConfigEntry.runtime_data` and the current options-flow API instead of `hass.data` and the deprecated `config_entry` argument.

### Development
- First automated test suite (config flow, setup/unload, entities, writes, failure handling, payload conversion), run in CI alongside HACS and hassfest validation.

## 0.2.2

- Bluetooth stability: two read attempts per poll, then retry cooldowns of 2, 5 and 10 minutes.
- Setup no longer fails while the heater is unreachable, so the connectivity sensor is always created.

## 0.2.1

- Add an always-available diagnostic connectivity binary sensor for Home Assistant automations and external monitoring.
- Serialize Bluetooth read and write sessions to avoid overlapping GATT connections.
- Add graduated cooldowns (60–300 seconds, changed to 2–10 minutes in 0.2.2) after repeated failed polling cycles.
- Reduce repeated Bluetooth error warnings and log connection recovery.
- Keep existing stale-state and Home Assistant repair behavior.

## 0.2.0

- Move the mode selector to configuration entities.
- Rename the disabled-by-default diagnostic temperature sensor to uncorrected temperature.
- Refine icons for mode, power, calibration, transition duration, sunrise, sunset, and diagnostic temperature entities.
- Improve entity availability by keeping short BLE interruptions quiet while marking data unavailable when it becomes stale.
- Refresh and verify device state after write operations.
- Add a Home Assistant repair issue for persistent Bluetooth communication failures.

## 0.1.6

- Replace the broken/generated-looking brand icon with a cleaner Flow Heater focused design.
- No integration logic changes.

## 0.1.5

- Fix reload handling after integration option changes.
- Fix coordinator config entry handling for `async_config_entry_first_refresh`.
- Move maximum power, temperature calibration, and transition duration to configuration entities.
- Improve branding with a new Flow Heater focused icon and README banner.

## 0.1.4

- Improve German entity translations.
- Use Home Assistant entity translation keys for heater controls.
- Adjust preferred number entity ordering.

## 0.1.3

- Replace the empty brand icon with a visible integration icon.
- Reorder number entities so temperature calibration appears below transition duration and max power appears last.

## 0.1.2

- Add retries for temporary BLE read failures.
- Keep the last known state when a later polling update fails temporarily.

## 0.1.1

- Fix options flow crash when opening the integration configuration dialog.

## 0.1.0

- Initial HACS-ready development release
- Add Bluetooth discovery for `Flow Heater BT`
- Add manual setup flow with discovered-device selection and BLE address fallback
- Require user confirmation for Bluetooth-discovered devices
- Add climate entity for heater on/off and target temperature
- Add mode select entity (`fixed` / `day_night`)
- Add max power control
- Add night temperature control
- Add sunrise and sunset time controls
- Add transition duration control
- Add temperature calibration control
- Add configurable polling interval option
- Add raw temperature as disabled-by-default diagnostic sensor
- Add diagnostics support
- Add English and German config flow translations
- Add validation workflow for HACS and hassfest
