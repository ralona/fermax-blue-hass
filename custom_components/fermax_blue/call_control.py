"""Live view and talk-back for one Fermax monitor.

A *session* is one stay in a Fermax call room (mediasoup), see streaming.py:

- Ringing: a viewer who opens the camera joins the ringing room receive-only.
  The call keeps ringing on the monitor and the phones until someone answers.
- Idle: opening the camera wakes the intercom (auto-on, like the camera button
  of the app); the room arrives as an ``Autoon`` push.
- Answering (``pickup``) publishes our audio: the call is taken by Home
  Assistant, the monitor and phones stop ringing and the visitor's audio flows.
  It happens on the first microphone packet of a WebRTC viewer, or with the
  answer button. Hanging up ends the call for everyone.

The WebRTC bridge (webrtc_bridge.py) talks to this object through
``ensure_stream``, ``pickup``, ``stream_session``, ``last_photo`` and
``wake_progress``.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

import aiohttp

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import (
    DEFAULT_CONVERSATION_TIMEOUT,
    DEFAULT_PREVIEW_TIMEOUT,
    EVENT_TRANSCRIPTION,
    SIGNAL_LIVE,
    SIGNAL_PHOTO,
    SIGNALING_DOMAIN,
    WEBRTC_START_TIMEOUT,
)

if TYPE_CHECKING:
    from .push import FermaxPushListener
    from .streaming import FermaxStreamSession

_LOGGER = logging.getLogger(__name__)

DEFAULT_OUT_GAIN_DB = 9.0  # speech at -18 dBFS is faint on the panel speaker
WAKE_FAILED_SHOWN = 10.0  # s the red wake-up bar stays after a failure
AUTOON_CONFLICT_RETRIES = (2, 4, 8)  # s between auto-on retries on 409
# s after the last viewer closes the camera before leaving the call: a viewer
# that reconnects (page reload, app back in front) keeps it
VIEWER_LEAVE_GRACE = 5.0


def _positive_int(value: Any, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default


def trusted_signaling_url(url: str | None) -> bool:
    """Only join rooms on Fermax's own signaling servers."""
    try:
        parsed = urlparse(url or "")
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme in ("https", "wss") and host.endswith(SIGNALING_DOMAIN)


class FermaxCallControl:
    """Live session of one monitor: wake, join, answer, hang up."""

    def __init__(
        self, hass: HomeAssistant, entry_id: str, listener: FermaxPushListener, device_id: str
    ) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self.device_id = device_id
        self._listener = listener
        self.webrtc_token = secrets.token_urlsafe(32)
        self._session: FermaxStreamSession | None = None
        self._room: dict[str, Any] = {}
        self._conversation_timeout = DEFAULT_CONVERSATION_TIMEOUT
        self._ring: dict[str, Any] | None = None  # the call ringing now, if any
        self._session_is_ring = False
        self._autoon_pending: asyncio.Future[dict[str, Any]] | None = None
        self._wake: tuple[str, float] | None = None
        self._wake_lock = asyncio.Lock()
        self._stop_unsub: Callable[[], None] | None = None
        self._viewers: set[object] = set()
        self._viewers_gone_unsub: Callable[[], None] | None = None
        self._last_photo: bytes | None = None
        self._unsub_photo: Callable[[], None] | None = None
        self._tasks: set[asyncio.Task] = set()
        self.out_gain_db = DEFAULT_OUT_GAIN_DB  # louder voice at the street panel (number entity)
        self.transcribe = False  # switch entity: transcribe the visitor
        self.transcript: list[dict[str, Any]] = []  # utterances of the current or last call
        self._splitter: Any = None

    # ------------------------------------------------------------------
    # State read by the entities and the WebRTC bridge
    # ------------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        self._unsub_photo = async_dispatcher_connect(
            self.hass, f"{SIGNAL_PHOTO}_{self.entry_id}", self._on_photo
        )

    async def async_stop(self) -> None:
        if self._unsub_photo:
            self._unsub_photo()
        for task in list(self._tasks):
            task.cancel()
        await self.stop_stream()

    @callback
    def _on_photo(self, device_id: str, photo: bytes, *_: Any) -> None:
        if device_id == self.device_id:
            self._last_photo = photo

    @property
    def last_photo(self) -> bytes | None:
        """Picture shown while there is no live video."""
        return self._last_photo

    @property
    def stream_session(self) -> FermaxStreamSession | None:
        return self._session

    @property
    def has_active_stream(self) -> bool:
        return bool(self._session and self._session.is_active)

    @property
    def ringing(self) -> bool:
        return self._ring is not None

    @property
    def watched(self) -> bool:
        """Somebody has the camera open (and may be talking)."""
        return bool(self._viewers)

    @property
    def picked_up(self) -> bool:
        return bool(self.has_active_stream and self._session and self._session.picked_up)

    @property
    def available(self) -> bool:
        """The optional WebRTC stack is installed and the push channel is up."""
        return bool(self._listener.live and self._listener.fcm_token)

    def wake_progress(self) -> float | None:
        """Percent of the intercom wake-up, -1 right after a failure, None otherwise."""
        if self._wake is None or self.has_active_stream:
            return None
        stage, since = self._wake
        elapsed = time.monotonic() - since
        if stage == "failed":
            return -1.0 if elapsed < WAKE_FAILED_SHOWN else None
        if elapsed > WEBRTC_START_TIMEOUT:
            return None
        start = 10.0 if stage == "request" else 50.0
        return min(95.0, start + (95.0 - start) * elapsed / (elapsed + 8.0))

    def _set_wake(self, stage: str | None) -> None:
        self._wake = (stage, time.monotonic()) if stage else None

    @callback
    def _notify(self) -> None:
        async_dispatcher_send(self.hass, f"{SIGNAL_LIVE}_{self.entry_id}_{self.device_id}")

    def _spawn(self, coro: Any, name: str) -> None:
        task = self.hass.async_create_background_task(coro, f"fermax_blue_{name}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # ------------------------------------------------------------------
    # Pushes (called by FermaxPushListener)
    # ------------------------------------------------------------------

    @callback
    def on_ring(self, data: dict[str, Any]) -> None:
        """A doorbell call is ringing: remember its room in case someone wants to join."""
        room_id = data.get("RoomId")
        socket_url = data.get("SocketUrl")
        if not room_id or not trusted_signaling_url(socket_url):
            return
        self._ring = {
            "room_id": room_id,
            "socket_url": socket_url,
            "fermax_token": data.get("FermaxToken") or "",
            "target": (data.get("DeviceId") or self.device_id, data.get("CallAs") or self.device_id),
            "preview_timeout": _positive_int(data.get("PreviewTimeout"), DEFAULT_PREVIEW_TIMEOUT),
            "conversation_timeout": _positive_int(
                data.get("ConversationTimeout"), DEFAULT_CONVERSATION_TIMEOUT
            ),
        }
        self._notify()

    @callback
    def on_call_end(self, room_id: str | None) -> None:
        if self._ring and (room_id is None or self._ring["room_id"] == room_id):
            self._ring = None
            self._notify()

    @callback
    def on_autoon(self, data: dict[str, Any]) -> None:
        """Room of a camera wake-up (ours, or a source change of our session)."""
        room_id = data.get("RoomId")
        socket_url = data.get("SocketUrl")
        if not room_id or not trusted_signaling_url(socket_url):
            _LOGGER.warning("Fermax Blue: auto-on push without a usable room, ignored")
            return
        room = {
            "room_id": room_id,
            "socket_url": socket_url,
            "fermax_token": data.get("FermaxToken") or "",
            "target": (data.get("DeviceId") or self.device_id, data.get("CallAs") or self.device_id),
            "preview_timeout": _positive_int(data.get("PreviewTimeout"), DEFAULT_PREVIEW_TIMEOUT),
            "conversation_timeout": _positive_int(
                data.get("ConversationTimeout"), DEFAULT_CONVERSATION_TIMEOUT
            ),
        }
        if self._autoon_pending and not self._autoon_pending.done():
            self._autoon_pending.set_result(room)
        elif self._session is not None:
            # The panel moved our session to another room (video source change)
            self._spawn(self._start_session(room, receive_only=False), "follow_room")

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    async def ensure_stream(self) -> FermaxStreamSession | None:
        """Live session for a viewer: join the ring, or wake the intercom."""
        async with self._wake_lock:
            if self.has_active_stream:
                return self._session
            if self._ring is not None:
                self._set_wake("joining")
                await self._start_session(self._ring, receive_only=True, ring=True)
            else:
                room = await self._wake_intercom()
                if room is None:
                    self._set_wake("failed")
                    self._notify()
                    return None
                self._set_wake("joining")
                # As in the app, a camera preview is attended from the start: its audio
                # and the return channel exist only once our producer is published
                await self._start_session(room, receive_only=False)
            if not self.has_active_stream:
                self._set_wake("failed")
                self._notify()
                return None
            return self._session

    async def _wake_intercom(self) -> dict[str, Any] | None:
        """Auto-on and wait for its room."""
        fcm_token = self._listener.fcm_token
        if not fcm_token:
            return None
        self._set_wake("request")
        self._notify()
        loop = asyncio.get_running_loop()
        self._autoon_pending = loop.create_future()
        try:
            for attempt, delay in enumerate((0, *AUTOON_CONFLICT_RETRIES)):
                if delay:
                    await asyncio.sleep(delay)
                try:
                    reply = await self._listener.integration.auto_on(self.device_id, fcm_token)
                    _LOGGER.info(
                        "Fermax Blue: camera of %s waking up (%s)",
                        self.device_id, reply.get("reason") or reply.get("description") or "ok",
                    )
                    break
                except aiohttp.ClientResponseError as err:
                    if err.status != 409 or attempt == len(AUTOON_CONFLICT_RETRIES):
                        _LOGGER.warning("Fermax Blue: camera wake-up refused: %s", err.status)
                        return None
                    _LOGGER.debug("Auto-on 409 (a session is closing), retrying")
            try:
                async with asyncio.timeout(WEBRTC_START_TIMEOUT):
                    return await self._autoon_pending
            except TimeoutError:
                _LOGGER.warning("Fermax Blue: the intercom did not open a room after auto-on")
                return None
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Fermax Blue: camera wake-up failed: %s", err)
            return None
        finally:
            self._autoon_pending = None

    async def _start_session(
        self, room: dict[str, Any], *, receive_only: bool, ring: bool = False
    ) -> None:
        from .streaming import FermaxStreamSession

        await self.stop_stream()
        fcm_token = self._listener.fcm_token
        oauth = room.get("fermax_token") or await self._listener.integration.async_valid_access_token()
        if not fcm_token or not oauth:
            return

        @callback
        def _on_end() -> None:
            if self._session is not session:
                return
            if session.latest_frame_raw:
                self._last_photo = session.latest_frame_raw
            self._flush_transcription()
            self._clear_session()
            self._notify()

        session = FermaxStreamSession(
            signaling_url=room["socket_url"],
            oauth_token=oauth,
            fcm_token=fcm_token,
            room_id=room["room_id"],
            on_end=_on_end,
            media_root=self.hass.config.media_dirs.get("local", "/media"),
            receive_only=receive_only,
            record=False,
            full_decode=lambda: False,
            out_gain=lambda: 10 ** (self.out_gain_db / 20),
            on_panel_audio=self._on_panel_audio,
        )
        self.transcript = []
        self._splitter = None
        self._session = session
        self._session_is_ring = ring
        self._conversation_timeout = room["conversation_timeout"]
        self._room = room
        if not await session.start():
            if self._session is session:
                self._clear_session()
            _LOGGER.warning("Fermax Blue: could not join room %s", room["room_id"])
            self._notify()
            return
        if self._session is not session:
            return  # replaced while starting
        self._set_wake(None)
        _LOGGER.info(
            "Fermax Blue: live session in %s (%s)",
            room["room_id"], "watching" if receive_only else "answered",
        )
        # The server ends unanswered rooms after PreviewTimeout; this local
        # timer only cleans up if its end_up never arrives
        self._schedule_stop(
            room["preview_timeout"] if receive_only else room["conversation_timeout"]
        )
        self._notify()

    @callback
    def _schedule_stop(self, seconds: int) -> None:
        if self._stop_unsub:
            self._stop_unsub()

        @callback
        def _expire(_now: Any) -> None:
            self._stop_unsub = None
            self._spawn(self.stop_stream(), "auto_stop")

        self._stop_unsub = async_call_later(self.hass, seconds + 5, _expire)

    # ------------------------------------------------------------------
    # Viewers: closing the camera leaves the call
    # ------------------------------------------------------------------

    @callback
    def viewer_opened(self, viewer: object) -> None:
        """A WebRTC viewer opened the camera."""
        self._viewers.add(viewer)
        if self._viewers_gone_unsub:
            self._viewers_gone_unsub()
            self._viewers_gone_unsub = None
        self._notify()

    @callback
    def viewer_closed(self, viewer: object) -> None:
        """A WebRTC viewer closed the camera: the last one leaves the call."""
        if viewer not in self._viewers:
            return
        self._viewers.discard(viewer)
        if not self._viewers:
            self._leave_when_unwatched(VIEWER_LEAVE_GRACE)
        self._notify()

    @callback
    def _leave_when_unwatched(self, delay: float) -> None:
        if self._viewers_gone_unsub:
            self._viewers_gone_unsub()

        @callback
        def _expire(_now: Any) -> None:
            self._viewers_gone_unsub = None
            session = self._session
            if self._viewers:
                return
            if session is None:
                if self._wake_lock.locked():  # still joining: leave once it is up
                    self._leave_when_unwatched(1.0)
                return
            playing = getattr(session, "playing_until", 0.0) - time.monotonic()
            if playing > 0:  # a message to the visitor is still going out
                self._leave_when_unwatched(playing)
                return
            _LOGGER.info("Fermax Blue: camera closed, leaving the call")
            self._spawn(self.stop_stream(), "viewer_left")

        self._viewers_gone_unsub = async_call_later(self.hass, delay, _expire)

    @callback
    def _clear_session(self) -> None:
        if self._viewers_gone_unsub:
            self._viewers_gone_unsub()
            self._viewers_gone_unsub = None
        if self._stop_unsub:
            self._stop_unsub()
            self._stop_unsub = None
        self._session = None
        self._session_is_ring = False

    async def pickup(self) -> bool:
        """Answer the call of the current session (idempotent)."""
        session = self._session
        if not session or not session.is_active:
            return False
        if not session.picked_up and not await session.pickup():
            return False
        if self._session_is_ring:
            self._ring = None  # taken: nobody else can join it any more
        self._schedule_stop(self._conversation_timeout)
        _LOGGER.info("Fermax Blue: call answered from Home Assistant")
        self._notify()
        return True

    def incall_context(self) -> dict[str, str] | None:
        """Addressing of in-call actions (door opening) while a session is up."""
        if not self.has_active_stream or not self._listener.fcm_token:
            return None
        device_id, call_as = self._room["target"]
        return {
            "device_id": device_id,
            "room_id": self._room["room_id"],
            "fcm_token": self._listener.fcm_token,
            "call_as": call_as,
        }

    async def answer(self) -> bool:
        """Answer the ringing call: join it if needed, then pick up."""
        if not self.has_active_stream:
            if self._ring is None:
                return False
            async with self._wake_lock:
                if not self.has_active_stream and self._ring is not None:
                    await self._start_session(self._ring, receive_only=True, ring=True)
        return await self.pickup()

    async def stop_stream(self) -> None:
        """Leave the room. An answered call is hung up; a watched one keeps ringing."""
        session = self._session
        if session is None:
            return
        if session.latest_frame_raw:
            self._last_photo = session.latest_frame_raw
        self._flush_transcription()
        self._clear_session()
        with contextlib.suppress(Exception):
            await session.stop()
        self._notify()

    # ------------------------------------------------------------------
    # Transcription of the visitor
    # ------------------------------------------------------------------

    @callback
    def _on_panel_audio(self, pcm: bytes, rate: int) -> None:
        if not self.transcribe:
            return
        session = self._session
        if session is not None and getattr(session, "playing_until", 0.0) > time.monotonic():
            # Our own message coming back through the panel microphone: not the visitor
            if self._splitter is not None:
                self._splitter = None
            return
        if self._splitter is None:
            from .transcribe import UtteranceSplitter

            self._splitter = UtteranceSplitter(self._on_utterance)
        self._splitter.feed(pcm, rate)

    @callback
    def _flush_transcription(self) -> None:
        if self._splitter is not None:
            self._splitter.flush()
            self._splitter = None

    @callback
    def _on_utterance(self, pcm: bytes, rate: int) -> None:
        room_id = self._room.get("room_id")
        self._spawn(self._transcribe(pcm, rate, room_id, dt_util.now()), "transcribe")

    async def _transcribe(self, pcm: bytes, rate: int, room_id: str | None, when: Any) -> None:
        from .transcribe import async_transcribe

        try:
            text = await async_transcribe(self.hass, pcm, rate)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Fermax Blue: transcription failed: %s", err)
            return
        if not text:
            return
        item = {"hora": when.isoformat(timespec="seconds"), "texto": text, "sala": room_id}
        self.transcript.append(item)
        _LOGGER.info("Fermax Blue: visitor said: %s", text)
        self.hass.bus.async_fire(
            EVENT_TRANSCRIPTION,
            {"device_id": self.device_id, "room_id": room_id, "text": text, "time": item["hora"]},
        )
        self._notify()
