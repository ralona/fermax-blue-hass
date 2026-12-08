"""Volume of Home Assistant's voice at the street panel, per monitor."""
from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import english_entity_id, monitor_device_info


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    listener = hass.data[DOMAIN].get(f"{entry.entry_id}_push")
    if listener is None or not listener.controls:
        return
    integration = hass.data[DOMAIN][entry.entry_id].integration
    home_id = integration.get_home_info().get("id", "unknown")
    async_add_entities(
        FermaxPanelVolume(entry, listener.controls[monitor["device_id"]], monitor, home_id)
        for monitor in integration.get_monitors()
        if monitor["device_id"] in listener.controls
    )


class FermaxPanelVolume(RestoreNumber):
    """Gain (dB) of the audio sent to the panel: messages and the microphone.

    A soft limiter keeps loud parts from clipping, so higher values make
    speech louder rather than distorted.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "volumen_placa"
    _attr_icon = "mdi:volume-high"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = 0
    _attr_native_max_value = 18
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "dB"
    _attr_mode = NumberMode.SLIDER

    def __init__(self, entry: ConfigEntry, control: Any, monitor: dict[str, Any], home_id: str) -> None:
        self._control = control
        self._attr_unique_id = f"{entry.entry_id}_{monitor['device_id']}_volumen_placa"
        self.entity_id = english_entity_id("number", monitor, self._attr_translation_key)
        self._attr_device_info = monitor_device_info(monitor, home_id)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_number_data()) and last.native_value is not None:
            self._control.out_gain_db = float(last.native_value)

    @property
    def native_value(self) -> float:
        return self._control.out_gain_db

    async def async_set_native_value(self, value: float) -> None:
        self._control.out_gain_db = float(value)
        self.async_write_ha_state()
