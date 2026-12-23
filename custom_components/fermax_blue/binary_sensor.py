"""Whether doorbell calls can reach Home Assistant right now."""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_PUSH


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    # Added even without a listener (it failed at startup): that is when it matters
    async_add_entities([FermaxDoorbellConnection(
        entry, hass.data[DOMAIN].get(f"{entry.entry_id}_push"), hass.data[DOMAIN][entry.entry_id]
    )])


class FermaxDoorbellConnection(BinarySensorEntity):
    """One per account: all its monitors share the push connection."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "aviso_llamadas"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: ConfigEntry, listener: Any, coordinator: Any) -> None:
        self._listener = listener
        self._entry_id = entry.entry_id
        self._attr_unique_id = f"{entry.entry_id}_aviso_llamadas"
        # Not made from the home name, so automations and examples work everywhere
        self.entity_id = "binary_sensor.fermax_blue_doorbell_connection"
        self._attr_device_info = coordinator.home_device_info

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, f"{SIGNAL_PUSH}_{self._entry_id}", self.async_write_ha_state
            )
        )

    @property
    def is_on(self) -> bool:
        return bool(self._listener and self._listener.connected)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"reconexiones": self._listener.reconnections if self._listener else 0}
