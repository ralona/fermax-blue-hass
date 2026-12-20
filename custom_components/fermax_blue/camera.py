"""Live camera per monitor: video and audio of the intercom, microphone back to it.

Served as WebRTC through Home Assistant's go2rtc (see webrtc_bridge.py).
Opening the camera joins the call that is ringing, or wakes the intercom when
nobody rang. Talking (the first microphone packet) answers the call.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from typing import Any

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers import config_validation as cv, entity_platform
from homeassistant.helpers.entity_platform import AddEntitiesCallback
import voluptuous as vol

from .const import DOMAIN, SIGNAL_LIVE
from .entity import english_entity_id, monitor_device_info
from .tts_audio import async_tts_file
from .webrtc_bridge import webrtc_stream_source

try:  # Home Assistant 2026.x: two-way audio (Labs preview feature of the camera)
    from homeassistant.components.camera.entity import CameraEntityCapabilities
except ImportError:  # older versions: talk-back only with a card that captures the microphone
    CameraEntityCapabilities = None  # type: ignore[assignment,misc]

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    listener = hass.data[DOMAIN].get(f"{entry.entry_id}_push")
    if listener is None or not listener.controls:
        return  # no push channel: no rooms to join
    entity_platform.async_get_current_platform().async_register_entity_service(
        "send_audio", {vol.Required("file"): cv.string}, "async_send_audio"
    )
    entity_platform.async_get_current_platform().async_register_entity_service(
        "say",
        {
            vol.Required("message"): cv.string,
            vol.Optional("tts_entity"): cv.string,
            vol.Optional("language"): cv.string,
        },
        "async_say",
    )
    integration = hass.data[DOMAIN][entry.entry_id].integration
    home_id = integration.get_home_info().get("id", "unknown")
    async_add_entities(
        FermaxLiveCamera(entry, listener.controls[monitor["device_id"]], monitor, home_id)
        for monitor in integration.get_monitors()
        if monitor["device_id"] in listener.controls
    )


class FermaxLiveCamera(Camera):
    """Intercom camera with audio both ways."""

    _attr_has_entity_name = True
    _attr_translation_key = "camara"
    _attr_supported_features = CameraEntityFeature.STREAM | CameraEntityFeature.ON_OFF
    if CameraEntityCapabilities is not None:
        _attr_camera_entity_capabilities = CameraEntityCapabilities(two_way_audio=True)

    def __init__(self, entry: ConfigEntry, control: Any, monitor: dict[str, Any], home_id: str) -> None:
        super().__init__()
        self._control = control
        self._entry_id = entry.entry_id
        self._attr_unique_id = f"{entry.entry_id}_{monitor['device_id']}_camara"
        self.entity_id = english_entity_id("camera", monitor, self._attr_translation_key)
        self._attr_device_info = monitor_device_info(monitor, home_id)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_LIVE}_{self._entry_id}_{self._control.device_id}",
                self._on_change,
            )
        )

    @callback
    def _on_change(self) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self._control.available

    @property
    def is_streaming(self) -> bool:
        return self._control.has_active_stream

    @property
    def is_on(self) -> bool:
        return True

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "sonando": self._control.ringing,
            "descolgada": self._control.picked_up,
            "mirando": self._control.watched,
        }

    async def stream_source(self) -> str | None:
        return webrtc_stream_source(self.hass, self._control.webrtc_token)

    async def async_create_stream(self) -> None:
        """No HLS: ffmpeg cannot open the webrtc: source. go2rtc reads stream_source()."""
        return None

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        session = self._control.stream_session
        if session is not None and session.latest_frame:
            return session.latest_frame
        return self._control.last_photo

    async def async_turn_on(self) -> None:
        """Watch the intercom: join the ring, or wake the camera (does not answer a ring)."""
        if await self._control.ensure_stream() is None:
            raise HomeAssistantError("No se pudo encender la cámara del telefonillo")

    async def async_turn_off(self) -> None:
        """Leave the room (an answered call is hung up)."""
        await self._control.stop_stream()

    async def async_send_audio(self, file: str) -> None:
        """Play an audio file to the visitor, answering the ringing call if needed."""
        if not self.hass.config.is_allowed_path(file):
            raise HomeAssistantError(f"Ruta no permitida: {file} (añádela a allowlist_external_dirs)")
        if not self._control.picked_up and not await self._control.answer():
            raise HomeAssistantError("No hay ninguna llamada en curso ni sonando")
        session = self._control.stream_session
        if session is None or not await session.send_audio(file):
            raise HomeAssistantError(f"No se pudo reproducir {file} en el telefonillo")

    async def async_say(
        self, message: str, tts_entity: str | None = None, language: str | None = None
    ) -> None:
        """Say a text through the panel, answering the ringing call if needed."""
        # The voice is made while the call is answered: the panel speaker needs ~3 s anyway
        voice = asyncio.ensure_future(async_tts_file(self.hass, message, tts_entity, language))
        path: str | None = None
        try:
            if not self._control.picked_up and not await self._control.answer():
                raise HomeAssistantError("No hay ninguna llamada en curso ni sonando")
            path = await voice
            session = self._control.stream_session
            if session is None or not await session.send_audio(path):
                raise HomeAssistantError("No se pudo decir el mensaje en el telefonillo")
        finally:
            if path is None:  # failed before playing: the file may still be on its way
                with contextlib.suppress(Exception):
                    path = await voice
            if path:
                await self.hass.async_add_executor_job(_remove, path)


def _remove(path: str) -> None:
    with contextlib.suppress(OSError):
        os.remove(path)
