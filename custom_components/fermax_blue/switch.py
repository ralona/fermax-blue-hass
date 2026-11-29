"""Mute calls in Home Assistant (Fermax "Do not disturb" for this client only)."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import monitor_device_info

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    listener = hass.data[DOMAIN].get(f"{entry.entry_id}_push")
    if listener is None or not listener.fcm_token:
        return  # push not available: muting has no meaning without it
    integration = coordinator.integration
    home_id = integration.get_home_info().get("id", "unknown")
    async_add_entities(
        (FermaxMuteSwitch(entry, listener, monitor, home_id) for monitor in integration.get_monitors()),
        update_before_add=True,
    )


class FermaxMuteSwitch(SwitchEntity):
    """While on, Fermax stops sending calls to Home Assistant. The monitor and phones still ring."""

    _attr_has_entity_name = True
    _attr_translation_key = "silenciar_llamadas"
    _attr_icon = "mdi:bell-off"

    def __init__(self, entry: ConfigEntry, listener: Any, monitor: dict[str, Any], home_id: str) -> None:
        self._listener = listener
        self._integration = listener.integration
        self._device_id = monitor["device_id"]
        self._attr_unique_id = f"{entry.entry_id}_{self._device_id}_silenciar"
        self._attr_device_info = monitor_device_info(monitor, home_id)

    async def async_update(self) -> None:
        try:
            self._attr_is_on = await self._integration.get_muted(self._device_id, self._listener.fcm_token)
            self._attr_available = True
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Could not read Fermax mute state: %s", err)
            self._attr_available = False

    async def _set(self, muted: bool) -> None:
        try:
            await self._integration.set_muted(self._device_id, self._listener.fcm_token, muted)
        except Exception as err:
            raise HomeAssistantError(f"No se pudo cambiar el silencio de Fermax: {err}") from err
        self._attr_is_on = muted
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)
