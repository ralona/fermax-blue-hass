"""Last visitor photo, taken by the panel at each call."""
from __future__ import annotations

import base64
import logging
from datetime import datetime
from typing import Any

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.storage import Store

from .const import DOMAIN, SIGNAL_PHOTO
from .entity import english_entity_id, monitor_device_info

_LOGGER = logging.getLogger(__name__)
STORE_VERSION = 1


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
        self.entity_id = english_entity_id("image", monitor, self._attr_translation_key)
        self._attr_device_info = monitor_device_info(monitor, home_id)
        self._attr_extra_state_attributes = {}
        # The last photo survives restarts (a few tens of KB in .storage)
        self._store: Store = Store(hass, STORE_VERSION, f"{DOMAIN}.{self._attr_unique_id}")

    async def async_added_to_hass(self) -> None:
        await self._restore_photo()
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
        self.hass.async_create_task(self._save_photo())

    async def _save_photo(self) -> None:
        try:
            await self._store.async_save({
                "image": base64.b64encode(self._image or b"").decode(),
                "taken": self._attr_image_last_updated.isoformat() if self._attr_image_last_updated else None,
                "attributes": self._attr_extra_state_attributes,
            })
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Could not store the last visitor photo: %s", err)

    async def _restore_photo(self) -> None:
        try:
            data = await self._store.async_load()
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Could not load the last visitor photo: %s", err)
            return
        if not data or not data.get("image"):
            return
        self._image = base64.b64decode(data["image"])
        if data.get("taken"):
            self._attr_image_last_updated = datetime.fromisoformat(data["taken"])
        self._attr_extra_state_attributes = data.get("attributes") or {}

    async def async_image(self) -> bytes | None:
        return self._image
