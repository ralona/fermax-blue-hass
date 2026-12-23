"""Real-time doorbell for Fermax Blue via Firebase Cloud Messaging (FCM).

Home Assistant registers itself as one more "phone" of the account: Fermax
pushes the call to it the moment the doorbell is pressed (~0.1 s), then the
panel photo is fetched from the call registry (~2 s later).
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from firebase_messaging import FcmPushClient, FcmRegisterConfig

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .const import (
    DOMAIN,
    EVENT_CALL,
    EVENT_CALL_END,
    FIREBASE_API_KEY,
    FIREBASE_APP_ID,
    FIREBASE_PACKAGE,
    FIREBASE_PROJECT_ID,
    FIREBASE_SENDER_ID,
    SIGNAL_CALL,
    SIGNAL_PHOTO,
    SIGNAL_PUSH,
)
from .fermax_integration import FermaxBlueIntegration
from .live import async_grab_frame, async_live_available

_LOGGER = logging.getLogger(__name__)

# Fermax adds the call (and its photo) to the call registry only when the call
# ends: ~30 s later if nobody answers, or when it is hung up. So the photo task
# polls slowly while the call rings and fast right after the CallEnd push.
PHOTO_POLL_INTERVAL = 3.0       # s, while ringing
PHOTO_POLL_AFTER_END = 1.5      # s, after CallEnd
PHOTO_ATTEMPTS_AFTER_END = 10   # ~15 s
CALL_MAX_SECONDS = 150          # GlobalTimeout (120 s) + margin
# firebase-messaging gives up for good after a few failures in a row (about 3 min
# without network, 3 errors, a login nobody answers), so the listener watches it.
WATCH_INTERVAL = timedelta(seconds=10)
RECONNECT_WAIT = timedelta(minutes=2)       # down this long: start the client again
RECONNECT_WAIT_MAX = timedelta(minutes=5)   # the wait doubles after each failed try
RECONNECTS_BEFORE_CHECKIN = 2   # then also check in with Google, as at startup
CLIENT_STOP_TIMEOUT = 5         # s
SENSITIVE_KEYS = {"FermaxToken", "fermaxOauthToken", "appToken", "token"}


def _b64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _header_param(value: str, name: str) -> str:
    """Pick `name=` from a header such as 'dh=<key>; p256ecdsa=<sig>'."""
    parts = [part.strip() for part in value.split(";")]
    for part in parts:
        if part.startswith(f"{name}="):
            return part[len(name) + 1:]
    return parts[0]


def _decrypt_push(credentials: dict, crypto_key: str, salt: str, raw_data: bytes) -> bytes:
    """Decrypt a Fermax push.

    firebase-messaging decodes the whole crypto-key header as the key, but Fermax
    signs its pushes (`dh=…; p256ecdsa=…`), which fails with "Invalid EC key".
    Returning b"" on failure lets the client ack and skip that message instead of
    receiving it again on every reconnect.
    """
    import http_ece
    from cryptography.hazmat.primitives.serialization import load_der_private_key

    try:
        keys = credentials["keys"]
        return http_ece.decrypt(
            raw_data,
            salt=_b64(_header_param(salt, "salt")),
            private_key=load_der_private_key(_b64(keys["private"]), password=None),
            dh=_b64(_header_param(crypto_key, "dh")),
            version="aesgcm",
            auth_secret=_b64(keys["secret"]),
        )
    except Exception:  # noqa: BLE001
        _LOGGER.warning("Skipping an undecryptable Fermax push", exc_info=True)
        return b""


def _redacted(data: dict[str, Any]) -> dict[str, Any]:
    return {k: ("***" if k in SENSITIVE_KEYS else v) for k, v in data.items()}


class FermaxPushListener:
    """Receives Fermax call pushes and dispatches them to the entities."""

    def __init__(self, hass: HomeAssistant, integration: FermaxBlueIntegration, entry_id: str) -> None:
        self.hass = hass
        self.integration = integration
        self.entry_id = entry_id
        self.fcm_token: str | None = None
        self._store = Store(hass, 1, f"{DOMAIN}.{entry_id}.push")
        self._stored: dict[str, Any] = {}
        self._client: FcmPushClient | None = None
        self._rooms: dict[str, dict[str, Any]] = {}  # RoomId -> call info, for CallEnd
        self._tasks: set[asyncio.Task] = set()
        self.connected = False  # calls can reach Home Assistant right now
        self.reconnections = 0  # times the watchdog brought the connection back
        self._unsub_watch: CALLBACK_TYPE | None = None
        self._waiting_since: datetime | None = None  # down (or last retried) since
        self._retries = 0  # in the current outage
        self._reconnecting = False
        self.live = False  # live-video snapshot available (optional WebRTC stack)
        self.controls: dict[str, Any] = {}  # device_id -> FermaxCallControl (live view, talk-back)

    async def async_start(self) -> None:
        await self.async_register()
        await self._client.start()
        self._unsub_watch = async_track_time_interval(
            self.hass, self._watch_connection, WATCH_INTERVAL, cancel_on_shutdown=True
        )
        _LOGGER.info("Fermax Blue: listening for doorbell calls")
        self._spawn(self._enable_live())

    async def async_register(self) -> None:
        """Get the push token from Google and give it to Fermax, without listening yet."""
        if not self._stored:
            self._stored = await self._store.async_load() or {}
            self._stored.setdefault("app_id", uuid.uuid4().hex[:22])
        self._client = self._new_client()
        self.fcm_token = await self._client.checkin_or_register()
        await self.integration.register_app_token(self._stored["app_id"], self.fcm_token)
        await self._store.async_save(self._stored)

    def _new_client(self) -> FcmPushClient:
        config = FcmRegisterConfig(
            project_id=FIREBASE_PROJECT_ID,
            app_id=FIREBASE_APP_ID,
            api_key=FIREBASE_API_KEY,
            messaging_sender_id=FIREBASE_SENDER_ID,
            bundle_id=FIREBASE_PACKAGE,
        )
        old = self._client
        client = FcmPushClient(
            self._on_push,
            config,
            (old and old.credentials) or self._stored.get("credentials"),
            self._on_credentials,
            # Already handled but maybe not confirmed to Google: do not get them again
            received_persistent_ids=list(old.persistent_ids) if old else None,
            http_client_session=async_get_clientsession(self.hass),
        )
        client._decrypt_raw_data = _decrypt_push  # see _decrypt_push
        return client

    @callback
    def _watch_connection(self, now: datetime) -> None:
        """Start the push client again when it has been down for a while."""
        if self._reconnecting:
            return
        client = self._client
        if client.is_started() and not any(task.done() for task in client.tasks):
            if self._retries:
                self.reconnections += 1
                _LOGGER.info("Fermax Blue: listening for doorbell calls again")
            self._waiting_since = None
            self._retries = 0
            self._set_connected(True)
            return
        self._set_connected(False)
        if self._waiting_since is None:
            self._waiting_since = now  # the client may still recover by itself
        elif now - self._waiting_since >= min(RECONNECT_WAIT * 2**self._retries, RECONNECT_WAIT_MAX):
            self._waiting_since = now
            self._reconnecting = True
            self._spawn(self._reconnect())

    async def _reconnect(self) -> None:
        _LOGGER.log(
            logging.DEBUG if self._retries else logging.WARNING,
            "Fermax Blue: the doorbell connection is down; connecting again",
        )
        self._retries += 1
        try:
            await self._stop_client()
            if self._retries > RECONNECTS_BEFORE_CHECKIN:
                await self.async_register()
            else:
                self._client = self._new_client()
            await self._client.start()
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Could not restart the push client: %s", err)
        finally:
            self._reconnecting = False

    @callback
    def _set_connected(self, connected: bool) -> None:
        if connected != self.connected:
            self.connected = connected
            async_dispatcher_send(self.hass, f"{SIGNAL_PUSH}_{self.entry_id}")

    async def _stop_client(self) -> None:
        """Stop the client and wait for its tasks, so two never listen at once."""
        if not self._client or not (tasks := list(self._client.tasks)):
            return  # never started: its stop() would fail
        with contextlib.suppress(Exception):
            await self._client.stop()
        for task in tasks:
            task.cancel()  # stop() does nothing when the client shut itself down
        await asyncio.wait(tasks, timeout=CLIENT_STOP_TIMEOUT)

    async def _enable_live(self) -> None:
        self.live = await async_live_available(self.hass)
        for control in self.controls.values():
            control._notify()  # the camera and call buttons become available

    async def async_stop(self) -> None:
        if self._unsub_watch:
            self._unsub_watch()
            self._unsub_watch = None
        for task in list(self._tasks):
            task.cancel()
        await self._stop_client()

    @callback
    def _on_credentials(self, credentials: dict) -> None:
        self._stored["credentials"] = credentials
        self.hass.async_create_task(self._store.async_save(self._stored))

    def _spawn(self, coro) -> None:
        task = self.hass.async_create_background_task(coro, f"{DOMAIN}_push")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    @callback
    def _on_push(self, notification: dict, persistent_id: str, _context: Any) -> None:
        data = notification.get("data", notification) if isinstance(notification, dict) else {}
        kind = str(data.get("FermaxNotificationType", ""))
        _LOGGER.debug("Fermax push %s: %s", kind, _redacted(data))

        device_id = data.get("DeviceId") or data.get("CallAs")
        room_id = data.get("RoomId")
        if kind == "Call":
            if room_id and self.live and data.get("SocketUrl"):
                pending_live = data["SocketUrl"]  # start the video first: it is the slow part
            else:
                pending_live = None
            call = {
                "device_id": device_id,
                "door_key": data.get("AccessDoorKey"),
                "door": self._door_name(device_id, data.get("AccessDoorKey")),
                "room_id": room_id,
                "received": datetime.now(timezone.utc),
                "ended": asyncio.Event(),
                "t0": time.monotonic(),
            }
            if pending_live:
                self._spawn(self._live_photo(call, pending_live))
            self._forget_old_calls()
            if room_id:
                self._rooms[room_id] = call
            self._dispatch(EVENT_CALL, call)
            self._spawn(self._ack(persistent_id))
            if room_id:
                self._spawn(self._fetch_photo(call))
            if control := self.controls.get(device_id):
                control.on_ring(data)
        elif kind in ("Autoon", "ChangeVideoSource"):
            self._spawn(self._ack_info(persistent_id))
            control = self.controls.get(device_id) or next(
                (c for c in self.controls.values() if c._autoon_pending), None
            )
            if control:
                control.on_autoon(data)
        elif kind == "CallAttend":
            # Answered on the monitor, a phone or by us: nobody else can join it now
            if control := self.controls.get(device_id):
                control.on_call_end(room_id)
        elif kind == "CallEnd":
            ring = self._rooms.pop(room_id, None) if room_id else None
            if ring is None and (ring := self._last_ring(device_id)):
                self._rooms.pop(ring["room_id"], None)
            if ring:
                ring["ended"].set()  # the registry entry (and photo) shows up now
            call = dict(ring or {"device_id": device_id, "room_id": room_id})
            call["missed"] = "missed" in str(data.get("NotificationTitleLocKey", ""))
            self._dispatch(EVENT_CALL_END, call)
            if control := self.controls.get(device_id):
                control.on_call_end(room_id)

    def _last_ring(self, device_id: str | None) -> dict[str, Any] | None:
        """Newest ring of that monitor still in progress (if CallEnd lacks/changes RoomId)."""
        rings = [c for c in self._rooms.values() if c["device_id"] == device_id]
        return max(rings, key=lambda c: c["received"]) if rings else None

    def _forget_old_calls(self) -> None:
        limit = datetime.now(timezone.utc) - timedelta(seconds=CALL_MAX_SECONDS)
        for room_id in [r for r, c in self._rooms.items() if c["received"] < limit]:
            self._rooms.pop(room_id, None)

    def _door_name(self, device_id: str | None, door_key: str | None) -> str | None:
        for monitor in self.integration.get_monitors():
            if monitor["device_id"] == device_id:
                return monitor["doors"].get(door_key, door_key)
        return door_key

    @callback
    def _dispatch(self, event_type: str, call: dict[str, Any]) -> None:
        async_dispatcher_send(self.hass, f"{SIGNAL_CALL}_{self.entry_id}", event_type, call)

    async def _ack(self, persistent_id: str) -> None:
        try:
            await self.integration.ack_call(persistent_id)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Could not ack Fermax call push: %s", err)

    async def _ack_info(self, persistent_id: str) -> None:
        try:
            await self.integration.ack_info(persistent_id)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Could not ack Fermax push: %s", err)

    @callback
    def _send_photo(
        self, call: dict[str, Any], photo: bytes, taken: datetime | None, source: str,
        timings: dict[str, float] | None = None,
    ) -> None:
        if call.get("photo_source") == "live":
            return  # keep the photo taken while ringing
        call["photo_source"] = source
        info: dict[str, Any] = {
            "puerta": call.get("door"),
            "origen": "directo" if source == "live" else "registro",
            "segundos_tras_timbre": round(time.monotonic() - call["t0"], 1) if "t0" in call else None,
        }
        if timings:
            info["tiempos"] = timings
        async_dispatcher_send(
            self.hass, f"{SIGNAL_PHOTO}_{self.entry_id}", call["device_id"], photo,
            taken or datetime.now(timezone.utc), info,
        )

    async def _live_photo(self, call: dict[str, Any], signaling_url: str) -> None:
        """Frame from the live preview while it rings."""
        token = self.integration.access_token
        if not token or self.integration._needs_refresh():
            token = await self.integration.async_valid_access_token()
        if not token:
            return
        timings: dict[str, float] = {}
        photo = await async_grab_frame(
            self.hass, signaling_url, call["room_id"], self.fcm_token, token, timings
        )
        if photo:
            self._send_photo(call, photo, datetime.now(timezone.utc), "live", timings)

    async def _fetch_photo(self, call: dict[str, Any]) -> None:
        """Wait for the photo of *this* call (matched by RoomId, never another call's)."""
        deadline = call["received"] + timedelta(seconds=CALL_MAX_SECONDS)
        attempts_after_end = 0
        while datetime.now(timezone.utc) < deadline and attempts_after_end < PHOTO_ATTEMPTS_AFTER_END:
            if call["ended"].is_set():
                attempts_after_end += 1
                await asyncio.sleep(PHOTO_POLL_AFTER_END)
            else:
                try:
                    await asyncio.wait_for(call["ended"].wait(), PHOTO_POLL_INTERVAL)
                    continue  # ended: switch to fast polling
                except TimeoutError:
                    pass
            if call.get("photo_source") == "live":
                break  # the live frame already arrived
            photo, taken = await self._photo_for_room(call["room_id"])
            if photo:
                self._send_photo(call, photo, taken, "registry")
                break
        else:
            _LOGGER.info("No photo found for call %s", call["room_id"])

    async def _photo_for_room(self, room_id: str) -> tuple[bytes | None, datetime | None]:
        try:
            registry = await self.integration.get_call_registry(self.fcm_token)
            entry = next((c for c in registry if c.get("roomId") == room_id), None)
            if entry and entry.get("photoId"):
                return await self.integration.get_photo(entry["photoId"]), _parse(entry.get("callInstant"))
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Photo for %s not available yet: %s", room_id, err)
        return None, None


def _parse(value: str | None) -> datetime:
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))

