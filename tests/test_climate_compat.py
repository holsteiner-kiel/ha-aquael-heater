"""The thermostat must work with and without HA's native_* temperature API (2026.11)."""

import importlib

from homeassistant.components.climate import ClimateEntity

from custom_components.aquael_heater import climate


def test_old_property_names_only_on_older_home_assistant():
    has_native = hasattr(ClimateEntity, "native_current_temperature")
    defines_old = "current_temperature" in vars(climate.AquaelHeaterClimate)
    assert defines_old is not has_native
    assert "native_current_temperature" in vars(climate.AquaelHeaterClimate)


def test_new_home_assistant_gets_only_native_names(monkeypatch):
    monkeypatch.setattr(ClimateEntity, "native_current_temperature", None, raising=False)
    try:
        reloaded = importlib.reload(climate)
        assert "current_temperature" not in vars(reloaded.AquaelHeaterClimate)
        assert "target_temperature" not in vars(reloaded.AquaelHeaterClimate)
    finally:
        monkeypatch.undo()
        importlib.reload(climate)
