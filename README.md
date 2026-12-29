# Aquael Heater

![Aquael Heater banner](docs/banner.svg)

Home Assistant custom integration for the **Aquael Flow Heater BT** and **Aquael Ultra Heater (Pro) BT** using Home Assistant Bluetooth and ESPHome Bluetooth Proxy.

> Based on community testing and reverse-engineered BLE/GATT characteristics; tested with an Aquael Flow Heater BT and an Aquael Ultra Heater Pro BT. Requires Home Assistant 2025.2 or newer.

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

## Installation via HACS custom repository

1. Open HACS
2. Go to **Integrations**
3. Open the three-dot menu
4. Choose **Custom repositories**
5. Add this repository URL
6. Category: **Integration**
7. Install **Aquael Heater**
8. Restart Home Assistant
9. Add the integration from **Settings → Devices & services**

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

Disabled by default:

- `sensor` - Raw temperature

## Notes

Each heater is set up as its own entry, so several heaters (also mixed models) can be used side by side. Both models expose the same settings; only their Bluetooth characteristics differ.

Support for the Ultra Heater (Pro) BT was contributed and tested on real hardware by [@gorylaliasgonzo-coder](https://github.com/gorylaliasgonzo-coder) in #9.

## Status

- HACS custom repository installation, Bluetooth discovery and manual setup: tested
- Climate, number, select and time entities: tested on Flow Heater BT and Ultra Heater Pro BT
- Automated test suite in CI (config flow, setup, entities, BLE session, both models)

## Diagnostics

**Settings → Devices & services → Aquael Heater → ⋮ → Download diagnostics** contains the current state, the number of Bluetooth connections opened since start and the raw status characteristic of the heater (Bluetooth addresses redacted). Please attach it to bug reports.
