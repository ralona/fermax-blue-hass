"""Real-time doorbell for Fermax Blue via Firebase Cloud Messaging (FCM).

Home Assistant registers itself as one more "phone" of the account: Fermax
pushes the call to it the moment the doorbell is pressed (~0.1 s), then the
panel photo is fetched from the call registry (~2 s later).
"""
from __future__ import annotations

import asyncio
import base64
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from firebase_messaging import FcmPushClient, FcmRegisterConfig

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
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
)
from .fermax_integration import FermaxBlueIntegration

_LOGGER = logging.getLogger(__name__)

PHOTO_POLL_INTERVAL = 1.5  # s
PHOTO_POLL_ATTEMPTS = 10   # ~15 s; the photo is usually ready after 2-4 s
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

    async def async_start(self) -> None:
        self._stored = await self._store.async_load() or {}
        self._stored.setdefault("app_id", uuid.uuid4().hex[:22])

        config = FcmRegisterConfig(
            project_id=FIREBASE_PROJECT_ID,
            app_id=FIREBASE_APP_ID,
            api_key=FIREBASE_API_KEY,
            messaging_sender_id=FIREBASE_SENDER_ID,
            bundle_id=FIREBASE_PACKAGE,
        )
        self._client = FcmPushClient(
            self._on_push,
            config,
            self._stored.get("credentials"),
            self._on_credentials,
            http_client_session=async_get_clientsession(self.hass),
        )
        self._client._decrypt_raw_data = _decrypt_push  # see _decrypt_push
        self.fcm_token = await self._client.checkin_or_register()
        await self.integration.register_app_token(self._stored["app_id"], self.fcm_token)
        await self._store.async_save(self._stored)
        await self._client.start()
        _LOGGER.info("Fermax Blue: listening for doorbell calls")

    async def async_stop(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        if self._client:
            await self._client.stop()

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
            call = {
                "device_id": device_id,
                "door_key": data.get("AccessDoorKey"),
                "door": self._door_name(device_id, data.get("AccessDoorKey")),
                "room_id": room_id,
                "received": datetime.now(timezone.utc),
            }
            if room_id:
                self._rooms[room_id] = call
            self._dispatch(EVENT_CALL, call)
            self._spawn(self._ack(persistent_id))
            self._spawn(self._fetch_photo(call))
        elif kind == "CallEnd":
            call = dict(self._rooms.pop(room_id, {"device_id": device_id, "room_id": room_id}))
            call["missed"] = "missed" in str(data.get("NotificationTitleLocKey", ""))
            self._dispatch(EVENT_CALL_END, call)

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

    async def _fetch_photo(self, call: dict[str, Any]) -> None:
        """Poll the call registry until the panel photo of *this* call is available."""
        since = call["received"] - timedelta(seconds=60)
        for _ in range(PHOTO_POLL_ATTEMPTS):
            await asyncio.sleep(PHOTO_POLL_INTERVAL)
            try:
                registry = await self.integration.get_call_registry(self.fcm_token)
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Call registry not available yet: %s", err)
                continue
            entry = next((c for c in registry if call["room_id"] and c.get("roomId") == call["room_id"]), None)
            if entry is None:  # fall back to the newest call of that monitor
                entry = next((c for c in registry if c.get("deviceId") == call["device_id"]
                              and _parse(c.get("callInstant")) >= since), None)
            if entry and entry.get("photoId"):
                try:
                    photo = await self.integration.get_photo(entry["photoId"])
                except Exception as err:  # noqa: BLE001
                    _LOGGER.debug("Photo not available yet: %s", err)
                    continue
                async_dispatcher_send(
                    self.hass, f"{SIGNAL_PHOTO}_{self.entry_id}", call["device_id"], photo,
                    _parse(entry.get("callInstant")), call.get("door"),
                )
                return
        _LOGGER.info("No photo found for call %s", call.get("room_id"))


def _parse(value: str | None) -> datetime:
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))

