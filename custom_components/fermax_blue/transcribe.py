"""Transcription of what the visitor says during a call answered by Home Assistant.

The panel audio (8 kHz) is cut into utterances by its loudness: speech is
whatever stands well above the noise floor of the street, and an utterance
ends after a short silence. Each utterance goes to the speech-to-text engine
of the preferred Assist pipeline (Settings > Voice assistants), so it works
with whatever engine is set up there: Home Assistant Cloud, Whisper…
"""
from __future__ import annotations

import logging
import math
import re
import unicodedata
from array import array
from collections.abc import AsyncIterable, Callable
from typing import Any

from homeassistant.core import HomeAssistant, callback

_LOGGER = logging.getLogger(__name__)

STT_RATE = 16000
FRAME_MS = 20
MIN_SPEECH_THRESHOLD = 600.0  # RMS: never call street noise speech
NOISE_FACTOR = 2.5  # speech is this many times above the noise floor
END_SILENCE_MS = 800  # an utterance ends after this much silence
PRE_ROLL_MS = 300  # keep the start of the first syllable
MIN_UTTERANCE_MS = 400  # shorter bursts are bangs and clicks, not words
MAX_UTTERANCE_MS = 15000  # long talk is cut into pieces


# Whisper was trained on subtitled videos: given noise without speech it writes
# their credits ("Subtítulos por la comunidad de Amara.org" in a real call).
# Only whole sentences that nobody says at a door; compared without accents.
_INVENTED = re.compile(
    r"""
    .*\bamara\s?\.?\s?org\b.*
    | (?:subtitulos|subtitulado|subtitles|subtitled|captions|sous-titres|untertitel|legendas)
      \s(?:\w+\s)?(?:por|by|par|von|pela|de\sla\scomunidad)\b.*
    | (?:muchas\s)?gracias\spor\sver\s(?:el|este|mi)\svideo.*
    | (?:thanks|thank\syou)\sfor\swatching.*
    | (?:no\solvides\s)?suscrib(?:ete|irte|anse)(?:\sal?\s(?:canal|mi\scanal|nuestro\scanal))?
    """,
    re.VERBOSE,
)


def drop_invented(text: str) -> str:
    """The text without the sentences a speech-to-text engine makes up from noise."""
    kept = []
    for sentence in re.split(r"(?<=[.!?…])\s+", text.strip()):
        plain = unicodedata.normalize("NFKD", sentence.casefold())
        plain = "".join(c for c in plain if not unicodedata.combining(c)).strip(" .,!?¡¿…\"'[]()-")
        if not _INVENTED.fullmatch(plain):
            kept.append(sentence)
    return " ".join(kept).strip()


def _rms(pcm: bytes) -> float:
    samples = array("h", pcm)
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


def _resample(pcm: bytes, rate: int, target: int = STT_RATE) -> bytes:
    """Linear resampling of s16 mono PCM (8 kHz telephone audio to 16 kHz)."""
    if rate == target:
        return pcm
    src = array("h", pcm)
    if not src:
        return b""
    out = array("h")
    ratio = rate / target
    count = int(len(src) / ratio)
    last = len(src) - 1
    for i in range(count):
        pos = i * ratio
        left = int(pos)
        right = min(left + 1, last)
        frac = pos - left
        out.append(int(src[left] * (1 - frac) + src[right] * frac))
    return out.tobytes()


class UtteranceSplitter:
    """Feeds 20 ms PCM frames, emits (pcm, rate) for every utterance."""

    def __init__(self, on_utterance: Callable[[bytes, int], None]) -> None:
        self._on_utterance = on_utterance
        self._noise: float | None = None
        self._rate = 8000
        self._pre: list[bytes] = []
        self._speech: list[bytes] = []
        self._silence_ms = 0
        self._speech_ms = 0
        self._voiced_ms = 0  # loud frames only: tells words from bangs

    @property
    def threshold(self) -> float:
        return max(MIN_SPEECH_THRESHOLD, (self._noise or 0.0) * NOISE_FACTOR)

    def feed(self, pcm: bytes, rate: int) -> None:
        self._rate = rate
        level = _rms(pcm)
        loud = level > self.threshold
        if not loud:
            # The floor follows quiet frames only: slowly up, quickly down
            if self._noise is None:
                self._noise = level
            else:
                weight = 0.02 if level > self._noise else 0.2
                self._noise += (level - self._noise) * weight
        if self._speech:
            self._speech.append(pcm)
            self._speech_ms += FRAME_MS
            self._silence_ms = 0 if loud else self._silence_ms + FRAME_MS
            self._voiced_ms += FRAME_MS if loud else 0
            if self._silence_ms >= END_SILENCE_MS or self._speech_ms >= MAX_UTTERANCE_MS:
                self._emit()
        elif loud:
            self._speech = [*self._pre, pcm]
            self._speech_ms = FRAME_MS * len(self._speech)
            self._silence_ms = 0
            self._voiced_ms = FRAME_MS
            self._pre = []
        else:
            self._pre.append(pcm)
            if len(self._pre) * FRAME_MS > PRE_ROLL_MS:
                self._pre.pop(0)

    def flush(self) -> None:
        """End of the call: whatever was being said is an utterance too."""
        if self._speech:
            self._emit()

    def _emit(self) -> None:
        speech, self._speech = self._speech, []
        voiced_ms = self._voiced_ms
        self._speech_ms = self._silence_ms = self._voiced_ms = 0
        if voiced_ms >= MIN_UTTERANCE_MS:
            self._on_utterance(b"".join(speech), self._rate)


def stt_engine_and_language(hass: HomeAssistant) -> tuple[str | None, str]:
    """Engine and language of the preferred Assist pipeline, else the default engine."""
    language = hass.config.language or "es"
    try:
        from homeassistant.components import assist_pipeline

        pipeline = assist_pipeline.async_get_pipeline(hass)
        if pipeline.stt_engine:
            return pipeline.stt_engine, pipeline.stt_language or language
    except Exception:  # noqa: BLE001
        _LOGGER.debug("No Assist pipeline available", exc_info=True)
    try:
        from homeassistant.components import stt

        return stt.async_default_engine(hass), language
    except Exception:  # noqa: BLE001
        return None, language


def engine_language(hass: HomeAssistant, engine: Any, language: str) -> str | None:
    """The engine's own tag for the language ("es" -> "es-ES"), None if it has none.

    The fallback engine gets Home Assistant's language ("es"), but engines such as
    Home Assistant Cloud only take region tags ("es-ES") and reject the audio otherwise.
    """
    supported = list(getattr(engine, "supported_languages", None) or [])
    if not supported or language in supported:
        return language
    from homeassistant.util import language as language_util

    matches = language_util.matches(language, supported, hass.config.country)
    return matches[0] if matches else None


async def async_transcribe(hass: HomeAssistant, pcm: bytes, rate: int) -> str | None:
    """Text of one utterance, or None when no engine is set up or it understood nothing."""
    from homeassistant.components import stt

    engine_id, language = stt_engine_and_language(hass)
    if not engine_id:
        _LOGGER.warning(
            "Fermax Blue: no speech-to-text engine; set one up in Settings > Voice assistants"
        )
        return None
    engine = stt.async_get_speech_to_text_engine(hass, engine_id)
    if engine is None:
        _LOGGER.warning("Fermax Blue: speech-to-text engine %s not found", engine_id)
        return None
    language = engine_language(hass, engine, language)
    if language is None:
        _LOGGER.warning(
            "Fermax Blue: speech-to-text engine %s does not support %s",
            engine_id,
            hass.config.language,
        )
        return None
    metadata = stt.SpeechMetadata(
        language=language,
        format=stt.AudioFormats.WAV,
        codec=stt.AudioCodecs.PCM,
        bit_rate=stt.AudioBitRates.BITRATE_16,
        sample_rate=stt.AudioSampleRates.SAMPLERATE_16000,
        channel=stt.AudioChannels.CHANNEL_MONO,
    )
    audio = await hass.async_add_executor_job(_resample, pcm, rate)

    async def _stream() -> AsyncIterable[bytes]:
        for start in range(0, len(audio), 4096):
            yield audio[start : start + 4096]

    process: Any = getattr(engine, "internal_async_process_audio_stream", None) or (
        engine.async_process_audio_stream
    )
    result = await process(metadata, _stream())
    if result.result != stt.SpeechResultState.SUCCESS or not (result.text or "").strip():
        return None
    text = drop_invented(result.text)
    if not text:
        _LOGGER.debug("Fermax Blue: transcription dropped, noise taken for words: %s", result.text)
    return text or None


@callback
def make_splitter(on_utterance: Callable[[bytes, int], None]) -> UtteranceSplitter:
    return UtteranceSplitter(on_utterance)
