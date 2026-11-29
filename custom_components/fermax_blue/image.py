"""Last visitor photo, taken by the panel at each call."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_PHOTO
from .entity import monitor_device_info


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    integration = coordinator.integration
    home_id = integration.get_home_info().get("id", "unknown")
    async_add_entities(
        FermaxLastVisitorImage(hass, entry, monitor, home_id) for monitor in integration.get_monitors()
    )


class FermaxLastVisitorImage(ImageEntity):
    """Updates ~2 s after each ring with the panel photo."""

    _attr_has_entity_name = True
    _attr_translation_key = "ultima_visita"
    _attr_content_type = "image/jpeg"

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, monitor: dict[str, Any], home_id: str) -> None:
        super().__init__(hass)
        self._entry = entry
        self._device_id = monitor["device_id"]
        self._image: bytes | None = None
        self._attr_unique_id = f"{entry.entry_id}_{self._device_id}_ultima_visita"
        self._attr_device_info = monitor_device_info(monitor, home_id)
        self._attr_extra_state_attributes = {}

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, f"{SIGNAL_PHOTO}_{self._entry.entry_id}", self._handle_photo
            )
        )

    @callback
    def _handle_photo(self, device_id: str, photo: bytes, taken: datetime, info: dict[str, Any]) -> None:
        if device_id != self._device_id:
            return
        self._image = photo
        self._attr_image_last_updated = taken
        self._attr_extra_state_attributes = {k: v for k, v in info.items() if v is not None}
        self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        return self._image
