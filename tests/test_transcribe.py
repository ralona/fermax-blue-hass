"""Transcription: utterance splitting and the sensor/event of what the visitor said."""
from __future__ import annotations

import math
from array import array
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant

from custom_components.fermax_blue.transcribe import UtteranceSplitter, _resample

from .test_call_control import FakeSession, _push, _setup

RATE = 8000
FRAME = RATE // 50  # 20 ms


def _frame(amplitude: float, phase: int = 0) -> bytes:
    return array(
        "h", (int(amplitude * math.sin(2 * math.pi * 300 * (phase + i) / RATE)) for i in range(FRAME))
    ).tobytes()


def _feed(splitter: UtteranceSplitter, amplitude: float, ms: int) -> None:
    for i in range(ms // 20):
        splitter.feed(_frame(amplitude, i * FRAME), RATE)


def test_splitter_finds_utterances_over_street_noise():
    out: list[tuple[bytes, int]] = []
    splitter = UtteranceSplitter(lambda pcm, rate: out.append((pcm, rate)))
    _feed(splitter, 350, 1000)  # street noise (~250 RMS)
    _feed(splitter, 4000, 1200)  # speech
    _feed(splitter, 350, 1000)  # pause: ends the utterance
    assert len(out) == 1 and out[0][1] == RATE
    seconds = len(out[0][0]) / 2 / RATE
    assert 1.2 <= seconds <= 2.5  # pre-roll + speech + trailing silence
    _feed(splitter, 4000, 200)  # a bang is not a word
    _feed(splitter, 350, 1000)
    assert len(out) == 1
    _feed(splitter, 4000, 600)
    splitter.flush()  # call ends mid-sentence
    assert len(out) == 2


def test_splitter_cuts_long_talk():
    out: list = []
    splitter = UtteranceSplitter(lambda pcm, rate: out.append(pcm))
    _feed(splitter, 300, 500)
    _feed(splitter, 4000, 32000)
    splitter.flush()
    assert len(out) == 3


def test_resample_doubles_telephone_audio():
    pcm = _frame(1000) * 50
    assert abs(len(_resample(pcm, 8000)) - 2 * len(pcm)) <= 4


async def test_transcript_sensor_and_event(hass: HomeAssistant):
    events = []
    hass.bus.async_listen("fermax_blue_transcription", events.append)
    with ExitStack() as stack:
        _, listener, control = await _setup(hass, stack)
        stack.enter_context(patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=None)))
        stt = stack.enter_context(patch(
            "custom_components.fermax_blue.transcribe.async_transcribe",
            AsyncMock(side_effect=["Traigo un paquete de Correos", None, "Vale, gracias"]),
        ))
        switch = next(s.entity_id for s in hass.states.async_all("switch") if "transcri" in s.entity_id)
        sensor = next(s.entity_id for s in hass.states.async_all("sensor") if "transcri" in s.entity_id)
        assert hass.states.get(switch).state == "off"

        listener._on_push({"data": _push("Call", "room-20")}, "0:20", None)
        await control.answer()
        feed = FakeSession.instances[-1].kwargs["on_panel_audio"]

        def talk() -> None:
            for amp, ms in ((300, 600), (4000, 1000), (300, 1000)):
                for i in range(ms // 20):
                    feed(_frame(amp, i * FRAME), RATE)

        talk()  # switch off: nothing is transcribed
        await hass.async_block_till_done()
        stt.assert_not_awaited()

        await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
        talk()
        await hass.async_block_till_done()
        state = hass.states.get(sensor)
        assert state.state == "Traigo un paquete de Correos"
        assert state.attributes["sala"] == "room-20"
        assert events[-1].data["text"] == "Traigo un paquete de Correos"

        talk()  # understood nothing: no change
        await hass.async_block_till_done()
        assert len(events) == 1

        for i in range(40):
            feed(_frame(4000, i * FRAME), RATE)
        await control.stop_stream()  # hang up mid-sentence: still transcribed
        await hass.async_block_till_done()
        state = hass.states.get(sensor)
        assert state.state == "Vale, gracias"
        assert [i["texto"] for i in state.attributes["conversacion"]] == [
            "Traigo un paquete de Correos", "Vale, gracias",
        ]


async def test_own_message_echo_is_not_transcribed(hass: HomeAssistant):
    import time

    with ExitStack() as stack:
        _, listener, control = await _setup(hass, stack)
        stack.enter_context(patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=None)))
        stt = stack.enter_context(patch(
            "custom_components.fermax_blue.transcribe.async_transcribe", AsyncMock(return_value="Hola"),
        ))
        control.transcribe = True
        listener._on_push({"data": _push("Call", "room-21")}, "0:21", None)
        await control.answer()
        session = FakeSession.instances[-1]
        feed = session.kwargs["on_panel_audio"]

        session.playing_until = time.monotonic() + 60  # HA's message is playing
        for amp, ms in ((300, 600), (4000, 1000), (300, 1000)):
            for i in range(ms // 20):
                feed(_frame(amp, i * FRAME), RATE)
        await hass.async_block_till_done()
        stt.assert_not_awaited()

        session.playing_until = 0.0  # message over: the visitor answers
        for amp, ms in ((300, 600), (4000, 1000), (300, 1000)):
            for i in range(ms // 20):
                feed(_frame(amp, i * FRAME), RATE)
        await hass.async_block_till_done()
        stt.assert_awaited_once()


async def test_engine_language_matches_region_tags(hass: HomeAssistant):
    """Cloud speech-to-text only takes "es-ES": "es" from the fallback must map to it."""
    from types import SimpleNamespace

    from custom_components.fermax_blue.transcribe import engine_language

    hass.config.country = "ES"
    cloud = SimpleNamespace(supported_languages=["en-US", "es-MX", "es-ES", "es-US"])
    assert engine_language(hass, cloud, "es") == "es-ES"
    assert engine_language(hass, cloud, "es-ES") == "es-ES"
    assert engine_language(hass, cloud, "eu") is None
    assert engine_language(hass, SimpleNamespace(supported_languages=["es"]), "es") == "es"
    assert engine_language(hass, SimpleNamespace(), "es") == "es"


def test_invented_sentences_are_dropped():
    from custom_components.fermax_blue.transcribe import drop_invented

    for noise in (
        "Subtítulos por la comunidad de Amara.org",  # real call, 2026-12-20
        "Subtítulos realizados por la comunidad de Amara.org",
        "Subtitles by the Amara.org community",
        "¡Gracias por ver el vídeo!",
        "¡Suscríbete al canal!",
        "Thanks for watching!",
    ):
        assert drop_invented(noise) == "", noise
    for speech in (
        "Soy el repartidor, traigo un paquete.",
        "Gracias.",
        "Vale, muchas gracias. ¡Adiós!",
        "Soy Amara, la vecina del segundo.",
        "Gracias por abrir.",
        "Vengo a ver el vídeo portero.",
        "Traigo los subtítulos que pidió.",
    ):
        assert drop_invented(speech) == speech, speech
    assert (
        drop_invented("Traigo un paquete. Subtítulos por la comunidad de Amara.org")
        == "Traigo un paquete."
    )


async def test_transcribe_returns_none_for_invented_text(hass: HomeAssistant):
    from types import SimpleNamespace

    from homeassistant.components import stt

    from custom_components.fermax_blue.transcribe import async_transcribe

    texts = iter(["Subtítulos por la comunidad de Amara.org", " Traigo un paquete "])

    async def _process(metadata, stream):
        async for _ in stream:
            pass
        return stt.SpeechResult(next(texts), stt.SpeechResultState.SUCCESS)

    engine = SimpleNamespace(supported_languages=["es"], async_process_audio_stream=_process)
    with (
        patch("custom_components.fermax_blue.transcribe.stt_engine_and_language", return_value=("stt.x", "es")),
        patch("homeassistant.components.stt.async_get_speech_to_text_engine", return_value=engine),
    ):
        assert await async_transcribe(hass, _frame(1000) * 50, RATE) is None
        assert await async_transcribe(hass, _frame(1000) * 50, RATE) == "Traigo un paquete"
