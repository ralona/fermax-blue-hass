"""What the visitor said in the last call answered from Home Assistant."""
from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_LIVE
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
        FermaxTranscriptSensor(entry, listener.controls[monitor["device_id"]], monitor, home_id)
        for monitor in integration.get_monitors()
        if monitor["device_id"] in listener.controls
    )


class FermaxTranscriptSensor(SensorEntity):
    """Last utterance as state; the whole conversation of the call in `conversacion`."""

    _attr_has_entity_name = True
    _attr_translation_key = "transcripcion"
    _attr_icon = "mdi:account-voice"

    def __init__(self, entry: ConfigEntry, control: Any, monitor: dict[str, Any], home_id: str) -> None:
        self._control = control
        self._entry_id = entry.entry_id
        self._attr_unique_id = f"{entry.entry_id}_{monitor['device_id']}_transcripcion"
        self.entity_id = english_entity_id("sensor", monitor, self._attr_translation_key)
        self._attr_device_info = monitor_device_info(monitor, home_id)
        self._seen = 0

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, f"{SIGNAL_LIVE}_{self._entry_id}_{self._control.device_id}", self._on_change
            )
        )

    @callback
    def _on_change(self) -> None:
        # Only a new utterance changes the state: the call ending keeps the last one
        if len(self._control.transcript) != self._seen:
            self._seen = len(self._control.transcript)
            if self._control.transcript:
                self._attr_native_value = self._control.transcript[-1]["texto"][:255]
                self._attr_extra_state_attributes = {
                    "conversacion": [dict(i) for i in self._control.transcript],
                    "sala": self._control.transcript[-1]["sala"],
                }
            self.async_write_ha_state()
