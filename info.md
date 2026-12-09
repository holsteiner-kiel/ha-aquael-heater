# Aquael Heater

Home Assistant custom integration for the **Aquael Flow Heater BT** and **Aquael Ultra Heater (Pro) BT** via Home Assistant Bluetooth or ESPHome Bluetooth Proxy.

Provides Bluetooth discovery, manual setup, climate control, max power, mode, night temperature, sunrise/sunset, transition duration, temperature calibration and a disabled-by-default raw temperature diagnostic sensor, plus a connectivity sensor for monitoring.

A connectable Bluetooth path is required because the heater is controlled through BLE/GATT reads and writes. For ESPHome Bluetooth Proxy, enable active connections:

```yaml
bluetooth_proxy:
  active: true
```
