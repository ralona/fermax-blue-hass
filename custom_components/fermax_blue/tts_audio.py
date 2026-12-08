"""Text to speech for the street panel (the ``fermax_blue.say`` action).

The voice is the one of the preferred Assist pipeline (Settings > Voice
assistants), or the default text-to-speech engine, unless the action names one.
"""
from __future__ import annotations

import logging
import os
import tempfile

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

_LOGGER = logging.getLogger(__name__)


def tts_engine_language_voice(hass: HomeAssistant) -> tuple[str | None, str | None, str | None]:
    """Engine, language and voice of the preferred Assist pipeline, else the default engine."""
    try:
        from homeassistant.components import assist_pipeline

        pipeline = assist_pipeline.async_get_pipeline(hass)
        if pipeline.tts_engine:
            return pipeline.tts_engine, pipeline.tts_language, pipeline.tts_voice
    except Exception:  # noqa: BLE001
        _LOGGER.debug("No Assist pipeline available", exc_info=True)
    from homeassistant.components import tts

    return tts.async_default_engine(hass), None, None


async def async_tts_file(
    hass: HomeAssistant, message: str, engine: str | None = None, language: str | None = None
) -> str:
    """Synthesize *message* into a temporary audio file; the caller deletes it."""
    from homeassistant.components import tts

    voice = None
    if not engine:
        engine, pipeline_language, voice = tts_engine_language_voice(hass)
        language = language or pipeline_language
    if not engine:
        raise HomeAssistantError("No hay ningún motor de texto a voz configurado")
    options = {"voice": voice} if voice else None
    try:
        media_id = tts.generate_media_source_id(
            hass, message, engine=engine, language=language, options=options
        )
        extension, audio = await tts.async_get_media_source_audio(hass, media_id)
    except Exception as err:
        raise HomeAssistantError(f"No se pudo generar la voz con {engine}: {err}") from err
    if not audio:
        raise HomeAssistantError(f"{engine} no devolvió audio")

    def _write() -> str:
        fd, path = tempfile.mkstemp(prefix="fermax_say_", suffix=f".{extension or 'mp3'}")
        with os.fdopen(fd, "wb") as out:
            out.write(audio)
        return path

    return await hass.async_add_executor_job(_write)
