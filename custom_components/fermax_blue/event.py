"""Doorbell event entities: fire the moment someone rings."""
from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, EVENT_CALL, EVENT_CALL_END, SIGNAL_CALL
from .entity import english_entity_id, monitor_device_info


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    integration = coordinator.integration
    home_id = integration.get_home_info().get("id", "unknown")
    async_add_entities(
        FermaxDoorbellEvent(entry, monitor, home_id) for monitor in integration.get_monitors()
    )


class FermaxDoorbellEvent(EventEntity):
    """`llamada` when the doorbell rings, `fin_llamada` when the call ends."""

    _attr_has_entity_name = True
    _attr_translation_key = "timbre"
    _attr_device_class = EventDeviceClass.DOORBELL
    _attr_event_types = [EVENT_CALL, EVENT_CALL_END]

    def __init__(self, entry: ConfigEntry, monitor: dict[str, Any], home_id: str) -> None:
        self._entry = entry
        self._device_id = monitor["device_id"]
        self._attr_unique_id = f"{entry.entry_id}_{self._device_id}_timbre"
        self.entity_id = english_entity_id("event", monitor, self._attr_translation_key)
        self._attr_device_info = monitor_device_info(monitor, home_id)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, f"{SIGNAL_CALL}_{self._entry.entry_id}", self._handle_call
            )
        )

    @callback
    def _handle_call(self, event_type: str, call: dict[str, Any]) -> None:
        if call.get("device_id") != self._device_id:
            return
        attributes = {
            "puerta": call.get("door"),
            "clave_puerta": call.get("door_key"),
            "id_llamada": call.get("room_id"),
        }
        if event_type == EVENT_CALL_END:
            attributes["perdida"] = call.get("missed", False)
        self._trigger_event(event_type, {k: v for k, v in attributes.items() if v is not None})
        self.async_write_ha_state()
