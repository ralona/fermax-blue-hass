"""Real-time doorbell: push decryption, event, photo and mute entities."""
from __future__ import annotations

import base64
import os
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import http_ece
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_component import async_update_entity

from custom_components.fermax_blue.const import DOMAIN
from custom_components.fermax_blue.push import _decrypt_push, _header_param

MONITOR = "203439395942500600520044"
PAIRINGS = [{
    "id": "pairing-1",
    "deviceId": MONITOR,
    "tag": "A32",
    "home": "Casa",
    "accessDoorMap": {
        "ZERO": {"title": "Interior", "visible": True, "accessId": {"block": 200, "subblock": -1, "number": 0}},
        "GENERAL": {"title": "Exterior", "visible": True, "accessId": {"block": 100, "subblock": -1, "number": 0}},
    },
}]
JPEG = b"\xff\xd8\xff\xe0fake-jpeg"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def test_header_param_ignores_vapid_signature():
    assert _header_param("dh=AAA; p256ecdsa=BBB", "dh") == "AAA"
    assert _header_param("p256ecdsa=BBB;dh=AAA", "dh") == "AAA"
    assert _header_param("salt=SSS", "salt") == "SSS"


def test_decrypt_signed_push_like_fermax():
    """Fermax pushes carry `dh=…; p256ecdsa=…`; upstream fails with Invalid EC key."""
    receiver = ec.generate_private_key(ec.SECP256R1())
    sender = ec.generate_private_key(ec.SECP256R1())
    auth_secret, salt = os.urandom(16), os.urandom(16)
    payload = b'{"FermaxNotificationType":"Call"}'
    raw = http_ece.encrypt(payload, salt=salt, private_key=sender,
                           dh=receiver.public_key().public_bytes(
                               serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint),
                           auth_secret=auth_secret, version="aesgcm")
    sender_pub = sender.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    credentials = {"keys": {
        "private": _b64(receiver.private_bytes(serialization.Encoding.DER,
                                               serialization.PrivateFormat.PKCS8,
                                               serialization.NoEncryption())),
        "secret": _b64(auth_secret),
    }}
    crypto_key = f"dh={_b64(sender_pub)}; p256ecdsa={_b64(os.urandom(65))}"
    assert _decrypt_push(credentials, crypto_key, f"salt={_b64(salt)}", raw) == payload


def test_decrypt_failure_returns_empty_instead_of_raising():
    assert _decrypt_push({"keys": {"private": "x", "secret": "y"}}, "dh=zz", "salt=zz", b"..") == b""


class FakePushClient:
    """Stands in for firebase_messaging.FcmPushClient."""

    instance: "FakePushClient | None" = None

    def __init__(self, callback, *args, **kwargs):
        self.callback = callback
        self.tasks = []
        self.persistent_ids = []
        self.credentials = None
        FakePushClient.instance = self

    async def checkin_or_register(self):
        return "fcm-token"

    async def start(self):
        return None

    async def stop(self):
        return None

    def is_started(self):
        return True

    def push(self, data: dict, persistent_id: str = "0:1%abc"):
        self.callback({"data": data}, persistent_id, None)


def _patches(live: bool):
    integration_cls = "custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration"

    async def _update(self):
        self.pairings = PAIRINGS
        return True

    return [
        patch("custom_components.fermax_blue.push.FcmPushClient", FakePushClient),
        patch("custom_components.fermax_blue.push.async_live_available", AsyncMock(return_value=live)),
        patch(f"{integration_cls}.authenticate", AsyncMock(return_value=True)),
        patch(f"{integration_cls}.get_pairings", AsyncMock(return_value=PAIRINGS)),
        patch(f"{integration_cls}._needs_refresh", return_value=False),
        patch(f"{integration_cls}.register_app_token", AsyncMock()),
        patch(f"{integration_cls}.get_muted", AsyncMock(return_value=False)),
        patch(f"{integration_cls}.update_data", _update),
    ]


async def _reload(hass: HomeAssistant, entry, live: bool = True):
    from contextlib import ExitStack
    with ExitStack() as stack:
        for p in _patches(live):
            stack.enter_context(p)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)


async def _setup(hass: HomeAssistant, live: bool = False):
    api = MagicMock()
    api.access_token = "token"
    api.pairings = PAIRINGS
    entry = MockConfigEntry(domain=DOMAIN, data={"email": "a@b.c", "password": "x"}, unique_id="a@b.c")
    entry.add_to_hass(hass)
    with patch("custom_components.fermax_blue.push.FcmPushClient", FakePushClient), \
         patch("custom_components.fermax_blue.push.async_live_available", AsyncMock(return_value=live)), \
         patch("custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration.authenticate",
               AsyncMock(return_value=True)), \
         patch("custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration.get_pairings",
               AsyncMock(return_value=PAIRINGS)), \
         patch("custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration._needs_refresh",
               return_value=False):
        integration_cls = "custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration"
        with patch(f"{integration_cls}.register_app_token", AsyncMock()) as register, \
             patch(f"{integration_cls}.get_muted", AsyncMock(return_value=False)):
            # update_data relies on get_pairings; make the instance keep the pairings
            async def _update(self):
                self.pairings = PAIRINGS
                return True
            with patch(f"{integration_cls}.update_data", _update):
                assert await hass.config_entries.async_setup(entry.entry_id)
                await hass.async_block_till_done(wait_background_tasks=True)
    return entry, register


async def test_ring_fires_event_with_door_and_then_photo(hass: HomeAssistant):
    entry, register = await _setup(hass)
    register.assert_awaited_once()
    assert register.await_args.args[1] == "fcm-token"

    event_id = next(s.entity_id for s in hass.states.async_all("event"))
    image_id = next(s.entity_id for s in hass.states.async_all("image"))
    integration_cls = "custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration"
    registry = [{"roomId": f"{MONITOR}_1795980087411", "deviceId": MONITOR,
                 "callInstant": datetime.now(timezone.utc).isoformat(), "photoId": "p1"}]
    with patch(f"{integration_cls}.ack_call", AsyncMock()) as ack, \
         patch(f"{integration_cls}.get_call_registry", AsyncMock(return_value=registry)), \
         patch(f"{integration_cls}.get_photo", AsyncMock(return_value=JPEG)), \
         patch("custom_components.fermax_blue.push.PHOTO_POLL_INTERVAL", 0), \
         patch("custom_components.fermax_blue.push.PHOTO_POLL_AFTER_END", 0):
        FakePushClient.instance.push({
            "FermaxNotificationType": "Call", "DeviceId": MONITOR, "CallAs": MONITOR,
            "AccessDoorKey": "GENERAL", "RoomId": f"{MONITOR}_1795980087411",
            "FermaxToken": "secret",
        })
        await hass.async_block_till_done()

        state = hass.states.get(event_id)
        assert state.attributes["event_type"] == "ring"
        assert state.attributes["puerta"] == "Exterior"
        assert state.attributes["clave_puerta"] == "GENERAL"
        assert state.attributes["id_llamada"] == f"{MONITOR}_1795980087411"
        ack.assert_awaited_once_with("0:1%abc")
        await hass.async_block_till_done(wait_background_tasks=True)

        image = hass.states.get(image_id)
        assert image.attributes.get("puerta") == "Exterior"
        assert image.state != "unknown"

    FakePushClient.instance.push({
        "FermaxNotificationType": "CallEnd", "DeviceId": MONITOR,
        "RoomId": f"{MONITOR}_1795980087411",
        "NotificationTitleLocKey": "notification_call_missed_title",
    }, "0:2%abc")
    await hass.async_block_till_done()
    state = hass.states.get(event_id)
    assert state.attributes["event_type"] == "fin_llamada"
    assert state.attributes["perdida"] is True
    assert state.attributes["puerta"] == "Exterior"  # remembered from the ring

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_calls_switch_is_the_opposite_of_fermax_mute(hass: HomeAssistant):
    await _setup(hass)
    switch_id = next(s.entity_id for s in hass.states.async_all("switch"))
    assert switch_id == "switch.a32_enable_calls_in_home_assistant"
    assert hass.states.get(switch_id).state == "on"  # not muted in Fermax
    integration_cls = "custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration"
    fermax = {"muted": False}  # what the server has stored

    async def _set(device_id, token, muted):
        fermax["muted"] = muted

    async def _get(device_id, token):
        return fermax["muted"]

    with patch(f"{integration_cls}.set_muted", AsyncMock(side_effect=_set)) as set_muted, \
         patch(f"{integration_cls}.get_muted", AsyncMock(side_effect=_get)):
        await hass.services.async_call("switch", "turn_off", {"entity_id": switch_id}, blocking=True)
        set_muted.assert_awaited_once_with(MONITOR, "fcm-token", True)
        assert hass.states.get(switch_id).state == "off"
        assert hass.states.get(switch_id).attributes["icon"] == "mdi:bell-off"
        set_muted.reset_mock()
        await hass.services.async_call("switch", "turn_on", {"entity_id": switch_id}, blocking=True)
        set_muted.assert_awaited_once_with(MONITOR, "fcm-token", False)
        assert hass.states.get(switch_id).state == "on"
        fermax["muted"] = True  # muted from elsewhere
        await async_update_entity(hass, switch_id)
        assert hass.states.get(switch_id).state == "off"


async def test_photo_never_taken_from_another_call(hass: HomeAssistant):
    """Seen live: the registry only lists a call once it ends; never show the previous one."""
    await _setup(hass)
    image_id = next(s.entity_id for s in hass.states.async_all("image"))
    integration_cls = "custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration"
    other_call = [{"roomId": f"{MONITOR}_111", "deviceId": MONITOR,
                   "callInstant": datetime.now(timezone.utc).isoformat(), "photoId": "old"}]
    with patch(f"{integration_cls}.ack_call", AsyncMock()), \
         patch(f"{integration_cls}.get_call_registry", AsyncMock(return_value=other_call)), \
         patch(f"{integration_cls}.get_photo", AsyncMock(return_value=JPEG)) as get_photo, \
         patch("custom_components.fermax_blue.push.PHOTO_POLL_INTERVAL", 0), \
         patch("custom_components.fermax_blue.push.PHOTO_POLL_AFTER_END", 0):
        FakePushClient.instance.push({"FermaxNotificationType": "Call", "DeviceId": MONITOR,
                                      "AccessDoorKey": "ZERO", "RoomId": f"{MONITOR}_222"})
        FakePushClient.instance.push({"FermaxNotificationType": "CallEnd", "DeviceId": MONITOR,
                                      "RoomId": f"{MONITOR}_222"}, "0:2%x")
        await hass.async_block_till_done(wait_background_tasks=True)
    get_photo.assert_not_awaited()
    assert hass.states.get(image_id).state == "unknown"


async def test_call_end_keeps_door_without_room_id(hass: HomeAssistant):
    await _setup(hass)
    event_id = next(s.entity_id for s in hass.states.async_all("event"))
    integration_cls = "custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration"
    with patch(f"{integration_cls}.ack_call", AsyncMock()), \
         patch(f"{integration_cls}.get_call_registry", AsyncMock(return_value=[])), \
         patch("custom_components.fermax_blue.push.PHOTO_POLL_INTERVAL", 0), \
         patch("custom_components.fermax_blue.push.PHOTO_POLL_AFTER_END", 0):
        FakePushClient.instance.push({"FermaxNotificationType": "Call", "DeviceId": MONITOR,
                                      "AccessDoorKey": "ZERO", "RoomId": f"{MONITOR}_333"})
        FakePushClient.instance.push({"FermaxNotificationType": "CallEnd", "DeviceId": MONITOR,
                                      "NotificationTitleLocKey": "notification_call_missed_title"}, "0:3%x")
        await hass.async_block_till_done(wait_background_tasks=True)
    state = hass.states.get(event_id)
    assert state.attributes["event_type"] == "fin_llamada"
    assert state.attributes["puerta"] == "Interior"


LIVE_JPEG = b"\xff\xd8\xff\xe0live-frame"


async def test_live_frame_while_ringing_wins_over_registry(hass: HomeAssistant):
    """The live preview frame (~3 s) is shown and the later registry photo does not replace it."""
    await _setup(hass, live=True)
    image_id = next(s.entity_id for s in hass.states.async_all("image"))
    integration_cls = "custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration"
    room = f"{MONITOR}_444"
    registry = [{"roomId": room, "deviceId": MONITOR,
                 "callInstant": datetime.now(timezone.utc).isoformat(), "photoId": "p"}]
    with patch(f"{integration_cls}.ack_call", AsyncMock()), \
         patch(f"{integration_cls}.async_valid_access_token", AsyncMock(return_value="oauth")), \
         patch(f"{integration_cls}.get_call_registry", AsyncMock(return_value=registry)), \
         patch(f"{integration_cls}.get_photo", AsyncMock(return_value=JPEG)) as get_photo, \
         patch("custom_components.fermax_blue.push.async_grab_frame",
               AsyncMock(return_value=LIVE_JPEG)) as grab, \
         patch("custom_components.fermax_blue.push.PHOTO_POLL_INTERVAL", 0), \
         patch("custom_components.fermax_blue.push.PHOTO_POLL_AFTER_END", 0):
        FakePushClient.instance.push({"FermaxNotificationType": "Call", "DeviceId": MONITOR,
                                      "AccessDoorKey": "GENERAL", "RoomId": room,
                                      "SocketUrl": "https://signaling.example:443"})
        await hass.async_block_till_done(wait_background_tasks=True)
        FakePushClient.instance.push({"FermaxNotificationType": "CallEnd", "DeviceId": MONITOR,
                                      "RoomId": room}, "0:9%x")
        await hass.async_block_till_done(wait_background_tasks=True)

    assert grab.await_args.args[1:5] == ("https://signaling.example:443", room, "fcm-token", "oauth")
    entity = hass.data["image"].get_entity(image_id)
    assert await entity.async_image() == LIVE_JPEG
    attrs = hass.states.get(image_id).attributes
    assert attrs["puerta"] == "Exterior"
    assert attrs["origen"] == "directo"
    assert "segundos_tras_timbre" in attrs
    get_photo.assert_not_awaited()


async def test_registry_photo_when_live_video_fails(hass: HomeAssistant):
    await _setup(hass, live=True)
    image_id = next(s.entity_id for s in hass.states.async_all("image"))
    integration_cls = "custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration"
    room = f"{MONITOR}_555"
    registry = [{"roomId": room, "deviceId": MONITOR,
                 "callInstant": datetime.now(timezone.utc).isoformat(), "photoId": "p"}]
    with patch(f"{integration_cls}.ack_call", AsyncMock()), \
         patch(f"{integration_cls}.async_valid_access_token", AsyncMock(return_value="oauth")), \
         patch(f"{integration_cls}.get_call_registry", AsyncMock(return_value=registry)), \
         patch(f"{integration_cls}.get_photo", AsyncMock(return_value=JPEG)), \
         patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=None)), \
         patch("custom_components.fermax_blue.push.PHOTO_POLL_INTERVAL", 0), \
         patch("custom_components.fermax_blue.push.PHOTO_POLL_AFTER_END", 0):
        FakePushClient.instance.push({"FermaxNotificationType": "Call", "DeviceId": MONITOR,
                                      "AccessDoorKey": "ZERO", "RoomId": room,
                                      "SocketUrl": "https://signaling.example:443"})
        FakePushClient.instance.push({"FermaxNotificationType": "CallEnd", "DeviceId": MONITOR,
                                      "RoomId": room}, "0:10%x")
        await hass.async_block_till_done(wait_background_tasks=True)
    entity = hass.data["image"].get_entity(image_id)
    assert await entity.async_image() == JPEG


async def test_last_photo_survives_restart(hass: HomeAssistant):
    """The photo is stored and restored when the integration is set up again."""
    entry, _ = await _setup(hass, live=True)
    image_id = next(s.entity_id for s in hass.states.async_all("image"))
    integration_cls = "custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration"
    with patch(f"{integration_cls}.ack_call", AsyncMock()), \
         patch(f"{integration_cls}.async_valid_access_token", AsyncMock(return_value="oauth")), \
         patch(f"{integration_cls}.get_call_registry", AsyncMock(return_value=[])), \
         patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=LIVE_JPEG)), \
         patch("custom_components.fermax_blue.push.PHOTO_POLL_INTERVAL", 0), \
         patch("custom_components.fermax_blue.push.PHOTO_POLL_AFTER_END", 0):
        FakePushClient.instance.push({"FermaxNotificationType": "Call", "DeviceId": MONITOR,
                                      "AccessDoorKey": "GENERAL", "RoomId": f"{MONITOR}_666",
                                      "SocketUrl": "https://signaling.example:443"})
        FakePushClient.instance.push({"FermaxNotificationType": "CallEnd", "DeviceId": MONITOR,
                                      "RoomId": f"{MONITOR}_666"}, "0:11%x")
        await hass.async_block_till_done(wait_background_tasks=True)
    before = hass.states.get(image_id).state

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    await _reload(hass, entry)

    entity = hass.data["image"].get_entity(image_id)
    assert await entity.async_image() == LIVE_JPEG
    restored = hass.states.get(image_id)
    assert restored.state == before
    assert restored.attributes["puerta"] == "Exterior"
