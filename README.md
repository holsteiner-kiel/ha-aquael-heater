# Aquael Heater

![Aquael Heater banner](docs/banner.svg)

Home Assistant custom integration for the **Aquael Flow Heater BT** and **Aquael Ultra Heater (Pro) BT** using Home Assistant Bluetooth and ESPHome Bluetooth Proxy.

> Based on community testing and reverse-engineered BLE/GATT characteristics; tested with an Aquael Flow Heater BT and an Aquael Ultra Heater Pro BT. Requires Home Assistant 2025.3 or newer.

## Features

- Bluetooth discovery for `Flow Heater BT` and `Ultra Heater BT`
- Manual setup by discovered device or BLE address
- Climate entity for on/off and target temperature
- Mode select entity (`fixed` / `day_night`)
- Night temperature number entity
- Sunrise and sunset time entities
- Configurable polling interval
- Raw temperature diagnostic sensor, disabled by default
- Configuration entities for maximum power, temperature calibration, and transition duration

## Requirements

- Home Assistant with Bluetooth support
- A Bluetooth adapter supported by Home Assistant, or an ESPHome Bluetooth Proxy
- For ESPHome Bluetooth Proxy, active connections must be enabled:

```yaml
bluetooth_proxy:
  active: true
```

<!-- ha-marketplace:exclude-start -->
## Installation

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=holsteiner-kiel&repository=ha-aquael-heater&category=integration)

1. Use the button above. It opens the Marketplace, or HACS on Home Assistant before 2026.11. You can also search for **Aquael Heater** there.
2. Install **Aquael Heater**
3. Restart Home Assistant if you are asked to
4. Add the integration from **Settings → Devices & services**
<!-- ha-marketplace:exclude-end -->

## Setup

The integration supports Bluetooth discovery for devices advertising as:

```text
Flow Heater BT
Ultra Heater BT
```

The model is detected from the advertised name. If discovery does not find the device, you can add it manually by BLE address and select the model, for example:

```text
AA:BB:CC:DD:EE:FF
```

If the wrong model was selected, change it with **Reconfigure** in the menu of the entry.

## Entities

Enabled by default:

- `climate` - the heater (on/off and target temperature)
- `select` - Mode
- `number` - Night temperature
- `time` - Sunrise
- `time` - Sunset

Configuration entities:

- `number` - Maximum power
- `number` - Temperature calibration
- `number` - Transition duration
- `switch` - Heating alarm (if provided by the heater)
- `switch` - Sound (if provided by the heater)
- `select` - Display unit (if provided by the heater)

Heating alarm, sound and display unit are not yet confirmed on an Ultra Heater. Their Bluetooth characteristics are assumed by analogy with the Flow Heater. If you own an Ultra Heater, please report in an issue whether they appear and work.

Disabled by default:

- `sensor` - Raw temperature

## Notes

Each heater is set up as its own entry, so several heaters (also mixed models) can be used side by side. Both models expose the same settings; only their Bluetooth characteristics differ.

Support for the Ultra Heater (Pro) BT was contributed and tested on real hardware by [@gorylaliasgonzo-coder](https://github.com/gorylaliasgonzo-coder) in #9.

## Status

- Installation as a custom repository, Bluetooth discovery and manual setup: tested
- Climate, number, mode and time entities: tested on Flow Heater BT and Ultra Heater Pro BT
- Heating alarm, sound and display unit: not yet confirmed on an Ultra Heater
- Automated test suite in CI (config flow, setup, entities, BLE session, both models)

## Diagnostics

**Settings → Devices & services → Aquael Heater → ⋮ → Download diagnostics** contains the current state, the number of Bluetooth connections opened since start and the raw status characteristic of the heater (Bluetooth addresses redacted). Please attach it to bug reports.

## Removal

Open **Settings → Devices & services → Aquael Heater**, choose **Delete** in the menu of the entry, then remove the repository in the Marketplace. The heater keeps its settings.
