"""Delay of the switchable audio track (what the panel and the viewer hear)."""
from __future__ import annotations

import asyncio
from fractions import Fraction
import time

import numpy as np
import pytest

pytest.importorskip("aiortc")
av = pytest.importorskip("av")

from custom_components.fermax_blue import streaming  # noqa: E402

RATE = 8000
SAMPLES = 160  # 20 ms of panel audio


def _frame(value: int, pts: int) -> av.AudioFrame:
    frame = av.AudioFrame.from_ndarray(
        np.full((1, SAMPLES), value, np.int16), format="s16", layout="mono"
    )
    frame.sample_rate = RATE
    frame.pts = pts
    frame.time_base = Fraction(1, RATE)
    return frame


class LiveSource:
    """Like an aiortc track: frames wait in ``_queue`` until read."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue = asyncio.Queue()

    async def recv(self) -> av.AudioFrame:
        return await self._queue.get()


class FileSource:
    """Like the file player of send_audio: every frame ready, no ``_queue``."""

    def __init__(self, frames: list) -> None:
        self._frames = list(frames)

    async def recv(self) -> av.AudioFrame:
        if not self._frames:
            raise StopIteration
        return self._frames.pop(0)


def _level(frame: av.AudioFrame) -> int:
    return int(np.median(frame.to_ndarray()[0]))


async def test_live_backlog_is_dropped_not_played_late() -> None:
    """After a stall, 1 s of waiting panel audio must not become 1 s of delay."""
    track = streaming._create_switchable_audio_track()
    source = LiveSource()
    track.set_source(source)
    for i in range(50):  # 1 s piled up while the event loop was busy
        source._queue.put_nowait(_frame(1000 + 100 * (i % 50), i * SAMPLES))

    await track.recv()
    waiting = source._queue.qsize()
    assert waiting * 0.02 <= streaming.MAX_LIVE_BACKLOG
    assert track.dropped_seconds >= 0.8


async def test_quiet_live_source_sends_silence_on_time() -> None:
    """A panel that sends nothing (silence suppression) must not hold frames back."""
    track = streaming._create_switchable_audio_track()
    track.set_source(LiveSource())
    await track.recv()
    started = time.monotonic()
    for _ in range(10):
        frame = await track.recv()
        assert _level(frame) == 0
    # 10 frames of 20 ms: real time plus a little slack, never 10 × a long timeout
    assert time.monotonic() - started < 0.2 + 10 * streaming.LIVE_SLACK


async def test_late_packet_after_silence_adds_no_delay() -> None:
    """Holes are covered by on-time silence, not filled again afterwards."""
    track = streaming._create_switchable_audio_track()
    source = LiveSource()
    track.set_source(source)
    for _ in range(25):  # 0.5 s with nothing from the panel
        await track.recv()
    # The panel speaks again; its timestamps jump 0.5 s ahead
    # (the resampler holds back a few ms, so it takes a couple of frames)
    for i in range(3):
        source._queue.put_nowait(_frame(3000, (25 + i) * SAMPLES))
    levels = [_level(await track.recv()) for _ in range(3)]
    assert any(level > 2000 for level in levels)
    assert track.dropped_seconds == 0


async def test_file_message_is_played_whole() -> None:
    """A recorded message is never dropped, however fast its frames are ready."""
    track = streaming._create_switchable_audio_track()
    frames = [_frame(2000, i * SAMPLES) for i in range(30)]
    track.set_source(FileSource(frames))
    loud = 0
    for _ in range(35):
        if _level(await track.recv()) > 1000:
            loud += 1
    assert loud >= 29
    assert track.dropped_seconds == 0
