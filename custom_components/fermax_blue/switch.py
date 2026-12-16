"""Calls in Home Assistant on/off (Fermax "Do not disturb" for this client only)."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.const import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN
from .entity import english_entity_id, monitor_device_info

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    listener = hass.data[DOMAIN].get(f"{entry.entry_id}_push")
    if listener is None or not listener.fcm_token:
        return  # push not available: no calls to switch on or off
    integration = coordinator.integration
    home_id = integration.get_home_info().get("id", "unknown")
    async_add_entities(
        (FermaxCallsSwitch(entry, listener, monitor, home_id) for monitor in integration.get_monitors()),
        update_before_add=True,
    )
    async_add_entities(
        FermaxTranscribeSwitch(entry, listener.controls[monitor["device_id"]], monitor, home_id)
        for monitor in integration.get_monitors()
        if monitor["device_id"] in listener.controls
    )


class FermaxCallsSwitch(SwitchEntity):
    """While on, calls reach Home Assistant. Off only mutes them here: the monitor and phones still ring.

    Fermax stores the opposite (muted), so the state is inverted on the way in and out.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "activar_llamadas"

    def __init__(self, entry: ConfigEntry, listener: Any, monitor: dict[str, Any], home_id: str) -> None:
        self._listener = listener
        self._integration = listener.integration
        self._device_id = monitor["device_id"]
        self._attr_unique_id = f"{entry.entry_id}_{self._device_id}_activar_llamadas"
        self.entity_id = english_entity_id("switch", monitor, self._attr_translation_key)
        self._attr_device_info = monitor_device_info(monitor, home_id)

    @property
    def icon(self) -> str:
        return "mdi:bell-off" if self.is_on is False else "mdi:bell-ring"

    async def async_update(self) -> None:
        try:
            self._attr_is_on = not await self._integration.get_muted(self._device_id, self._listener.fcm_token)
            self._attr_available = True
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Could not read Fermax mute state: %s", err)
            self._attr_available = False

    async def _set(self, enabled: bool) -> None:
        try:
            await self._integration.set_muted(self._device_id, self._listener.fcm_token, not enabled)
        except Exception as err:
            raise HomeAssistantError(f"No se pudo cambiar el aviso de llamadas de Fermax: {err}") from err
        self._attr_is_on = enabled
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)


class FermaxTranscribeSwitch(SwitchEntity, RestoreEntity):
    """Transcribe what the visitor says in calls answered from Home Assistant.

    The audio goes to the speech-to-text engine of the preferred Assist
    pipeline, which may be a cloud service: off by default.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "transcribir"
    _attr_icon = "mdi:text-to-speech"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, entry: ConfigEntry, control: Any, monitor: dict[str, Any], home_id: str) -> None:
        self._control = control
        self._attr_unique_id = f"{entry.entry_id}_{monitor['device_id']}_transcribir"
        self.entity_id = english_entity_id("switch", monitor, self._attr_translation_key)
        self._attr_device_info = monitor_device_info(monitor, home_id)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self._control.transcribe = last.state == "on"

    @property
    def is_on(self) -> bool:
        return self._control.transcribe

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._control.transcribe = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._control.transcribe = False
        self.async_write_ha_state()
