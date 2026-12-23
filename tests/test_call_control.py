"""Live view and talk-back: joining a ring, waking the camera, answering, hanging up."""
from __future__ import annotations

import asyncio
from contextlib import ExitStack
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant

from custom_components.fermax_blue.call_control import trusted_signaling_url
from custom_components.fermax_blue.const import DOMAIN

from .test_push import MONITOR, FakePushClient, _patches

INTEGRATION = "custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration"
SOCKET = "https://signaling-pro-eu01-duoxme.fermax.io:443"


class FakeSession:
    """Stands in for streaming.FermaxStreamSession (no network, no WebRTC)."""

    instances: list["FakeSession"] = []

    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.is_active = False
        self.picked_up = False
        self.stopped = False
        self.latest_frame = None
        self.latest_frame_raw = b"\xff\xd8last-frame"
        self._room_id = kwargs["room_id"]
        FakeSession.instances.append(self)

    async def start(self) -> bool:
        self.is_active = True
        if not self.kwargs["receive_only"]:
            self.picked_up = True
        return True

    async def pickup(self) -> bool:
        self.picked_up = True
        return True

    async def send_audio(self, path: str) -> bool:
        self.sent = path
        return self.picked_up

    async def stop(self) -> None:
        self.stopped = True
        self.is_active = False


async def _setup(hass: HomeAssistant, stack: ExitStack):
    FakeSession.instances = []
    entry = MockConfigEntry(domain=DOMAIN, data={"email": "a@b.c", "password": "x"}, unique_id="a@b.c")
    entry.add_to_hass(hass)
    for p in _patches(live=True):
        stack.enter_context(p)
    stack.enter_context(patch("custom_components.fermax_blue.streaming.FermaxStreamSession", FakeSession))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    listener = hass.data[DOMAIN][f"{entry.entry_id}_push"]
    return entry, listener, listener.controls[MONITOR]


def _push(kind: str, room: str, **extra) -> dict:
    return {
        "FermaxNotificationType": kind, "RoomId": room, "SocketUrl": SOCKET,
        "DeviceId": MONITOR, "FermaxToken": "push-token", "PreviewTimeout": "30",
        "ConversationTimeout": "90", **extra,
    }


def test_only_fermax_signaling_is_trusted():
    assert trusted_signaling_url(SOCKET)
    assert not trusted_signaling_url("https://evil.example.com/fermax.io")
    assert not trusted_signaling_url("http://signaling.fermax.io")
    assert not trusted_signaling_url(None)


async def test_entities_created(hass: HomeAssistant):
    with ExitStack() as stack:
        await _setup(hass, stack)
        assert any(s.entity_id.startswith("camera.") for s in hass.states.async_all("camera"))
        buttons = {s.entity_id for s in hass.states.async_all("button")}
        assert not any("descolgar" in b or "answer" in b for b in buttons)
        assert any("colgar" in b or "hang_up" in b for b in buttons)


async def test_viewer_joins_ringing_call_without_answering(hass: HomeAssistant):
    with ExitStack() as stack:
        _, listener, control = await _setup(hass, stack)
        auto_on = stack.enter_context(patch(f"{INTEGRATION}.auto_on", AsyncMock()))
        stack.enter_context(patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=None)))
        listener._on_push({"data": _push("Call", "room-1")}, "0:1", None)
        assert control.ringing

        session = await control.ensure_stream()
        assert session is FakeSession.instances[-1]
        assert session.kwargs["receive_only"] is True
        assert session.kwargs["room_id"] == "room-1"
        assert session.kwargs["oauth_token"] == "push-token"
        assert not session.picked_up  # still ringing on the monitor and phones
        auto_on.assert_not_awaited()

        assert await control.pickup()
        assert session.picked_up
        assert not control.ringing

        await control.stop_stream()
        assert session.stopped and control.stream_session is None


async def test_answer_joins_and_picks_up(hass: HomeAssistant):
    with ExitStack() as stack:
        _, listener, control = await _setup(hass, stack)
        stack.enter_context(patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=None)))
        listener._on_push({"data": _push("Call", "room-2")}, "0:2", None)
        assert await control.answer()
        session = FakeSession.instances[-1]
        assert session.kwargs["room_id"] == "room-2" and session.picked_up


async def test_answer_without_ring_fails(hass: HomeAssistant):
    with ExitStack() as stack:
        _, _, control = await _setup(hass, stack)
        assert not await control.answer()
        assert not FakeSession.instances


async def test_camera_wakes_intercom_and_joins_autoon_room(hass: HomeAssistant):
    with ExitStack() as stack:
        _, listener, control = await _setup(hass, stack)

        async def _auto_on(self, device_id, fcm_token):
            assert device_id == MONITOR and fcm_token == "fcm-token"
            hass.loop.call_later(0.05, listener._on_push, {"data": _push("Autoon", "room-3")}, "0:3", None)
            return {"reason": "ok"}

        stack.enter_context(patch(f"{INTEGRATION}.auto_on", _auto_on))
        ack = stack.enter_context(patch(f"{INTEGRATION}.ack_info", AsyncMock()))
        session = await control.ensure_stream()
        await hass.async_block_till_done()
        assert session is not None and session.kwargs["room_id"] == "room-3"
        assert session.kwargs["receive_only"] is False  # a preview is attended, as in the app
        ack.assert_awaited()


async def test_camera_wake_retries_on_conflict(hass: HomeAssistant):
    with ExitStack() as stack:
        _, listener, control = await _setup(hass, stack)
        calls = []

        async def _auto_on(self, device_id, fcm_token):
            calls.append(1)
            if len(calls) == 1:
                raise aiohttp.ClientResponseError(MagicMock(), (), status=409)
            hass.loop.call_later(0.05, listener._on_push, {"data": _push("Autoon", "room-4")}, "0:4", None)
            return {}

        stack.enter_context(patch(f"{INTEGRATION}.auto_on", _auto_on))
        stack.enter_context(patch(f"{INTEGRATION}.ack_info", AsyncMock()))
        stack.enter_context(patch("custom_components.fermax_blue.call_control.AUTOON_CONFLICT_RETRIES", (0.01,)))
        session = await control.ensure_stream()
        assert len(calls) == 2 and session.kwargs["room_id"] == "room-4"


async def test_camera_wake_gives_up_without_room(hass: HomeAssistant):
    with ExitStack() as stack:
        _, _, control = await _setup(hass, stack)
        stack.enter_context(patch(f"{INTEGRATION}.auto_on", AsyncMock(return_value={})))
        stack.enter_context(patch("custom_components.fermax_blue.call_control.WEBRTC_START_TIMEOUT", 0.05))
        assert await control.ensure_stream() is None
        assert control.wake_progress() == -1.0


async def test_untrusted_room_is_ignored(hass: HomeAssistant):
    with ExitStack() as stack:
        _, listener, control = await _setup(hass, stack)
        stack.enter_context(patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=None)))
        listener._on_push({"data": _push("Call", "room-5", SocketUrl="https://evil.example.com")}, "0:5", None)
        assert not control.ringing


async def test_call_end_and_attend_clear_the_ring(hass: HomeAssistant):
    with ExitStack() as stack:
        _, listener, control = await _setup(hass, stack)
        stack.enter_context(patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=None)))
        listener._on_push({"data": _push("Call", "room-6")}, "0:6", None)
        listener._on_push({"data": {"FermaxNotificationType": "CallAttend", "RoomId": "room-6", "CallAs": MONITOR}}, "0:7", None)
        assert not control.ringing
        listener._on_push({"data": _push("Call", "room-7")}, "0:8", None)
        listener._on_push({"data": {"FermaxNotificationType": "CallEnd", "RoomId": "room-7", "CallAs": MONITOR}}, "0:9", None)
        assert not control.ringing


async def test_door_button_uses_incall_order_during_a_call(hass: HomeAssistant):
    with ExitStack() as stack:
        _, listener, control = await _setup(hass, stack)
        stack.enter_context(patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=None)))
        incall = stack.enter_context(patch(f"{INTEGRATION}.open_door_incall", AsyncMock(return_value=True)))
        normal = stack.enter_context(patch(f"{INTEGRATION}.open_door", AsyncMock(return_value=True)))
        door = next(s.entity_id for s in hass.states.async_all("button") if "exterior" in s.entity_id)
        from homeassistant.helpers.entity_component import async_update_entity

        listener.integration.access_token = "token"  # door buttons need a session
        await async_update_entity(hass, door)

        await hass.services.async_call("button", "press", {"entity_id": door}, blocking=True)
        normal.assert_awaited_once()
        incall.assert_not_awaited()

        listener._on_push({"data": _push("Call", "room-8")}, "0:10", None)
        await control.answer()
        await hass.services.async_call("button", "press", {"entity_id": door}, blocking=True)
        incall.assert_awaited_once_with(
            device_id=MONITOR, room_id="room-8", fcm_token="fcm-token", call_as=MONITOR
        )
        assert normal.await_count == 1


async def test_session_end_keeps_last_frame(hass: HomeAssistant):
    with ExitStack() as stack:
        _, listener, control = await _setup(hass, stack)
        stack.enter_context(patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=None)))
        listener._on_push({"data": _push("Call", "room-9")}, "0:11", None)
        await control.ensure_stream()
        on_end = FakeSession.instances[-1].kwargs["on_end"]
        on_end()
        assert control.stream_session is None
        assert control.last_photo == b"\xff\xd8last-frame"
        await asyncio.sleep(0)


async def test_push_failure_retries_later_and_keeps_doors(hass: HomeAssistant):
    from datetime import timedelta

    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    with ExitStack() as stack:
        # Fails at startup and once more; the second retry works
        stack.enter_context(patch.object(
            FakePushClient, "checkin_or_register", AsyncMock(side_effect=[TimeoutError, TimeoutError, "fcm-token"])
        ))
        reload = stack.enter_context(patch.object(hass.config_entries, "async_schedule_reload"))
        entry = MockConfigEntry(domain=DOMAIN, data={"email": "a@b.c", "password": "x"}, unique_id="a@b.c")
        entry.add_to_hass(hass)
        for p in _patches(live=True):
            stack.enter_context(p)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert any("open_door" in s.entity_id for s in hass.states.async_all("button"))
        assert not hass.states.async_all("camera")
        reload.assert_not_called()
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=130))
        await hass.async_block_till_done()
        reload.assert_not_called()  # still down: the doors do not flicker
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=260))
        await hass.async_block_till_done()
        reload.assert_called_once_with(entry.entry_id)


async def test_send_audio_answers_and_plays(hass: HomeAssistant, tmp_path):
    import pytest
    from homeassistant.exceptions import HomeAssistantError

    audio = tmp_path / "hola.mp3"
    audio.write_bytes(b"x")
    hass.config.allowlist_external_dirs = {str(tmp_path)}
    with ExitStack() as stack:
        _, listener, control = await _setup(hass, stack)
        stack.enter_context(patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=None)))
        camera = next(s.entity_id for s in hass.states.async_all("camera"))
        with pytest.raises(HomeAssistantError):  # nothing ringing
            await hass.services.async_call(DOMAIN, "send_audio", {"entity_id": camera, "file": str(audio)}, blocking=True)
        with pytest.raises(HomeAssistantError):  # outside the allowed folders
            await hass.services.async_call(DOMAIN, "send_audio", {"entity_id": camera, "file": "/etc/passwd"}, blocking=True)

        listener._on_push({"data": _push("Call", "room-10")}, "0:12", None)
        await hass.services.async_call(DOMAIN, "send_audio", {"entity_id": camera, "file": str(audio)}, blocking=True)
        session = FakeSession.instances[-1]
        assert session.picked_up and session.sent == str(audio)


async def test_panel_volume_sets_session_gain(hass: HomeAssistant):
    with ExitStack() as stack:
        _, listener, control = await _setup(hass, stack)
        stack.enter_context(patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=None)))
        number = next(s.entity_id for s in hass.states.async_all("number"))
        assert float(hass.states.get(number).state) == 9.0
        await hass.services.async_call("number", "set_value", {"entity_id": number, "value": 12}, blocking=True)
        assert control.out_gain_db == 12.0
        listener._on_push({"data": _push("Call", "room-11")}, "0:13", None)
        await control.ensure_stream()
        gain = FakeSession.instances[-1].kwargs["out_gain"]()
        assert abs(gain - 10 ** (12 / 20)) < 1e-9


async def _watched_ring(hass, stack):
    _, listener, control = await _setup(hass, stack)
    stack.enter_context(patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=None)))
    listener._on_push({"data": _push("Call", "room-1")}, "0:1", None)
    viewer = object()
    control.viewer_opened(viewer)
    session = await control.ensure_stream()
    return control, session, viewer


def _later(hass, seconds):
    from datetime import timedelta

    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))


async def test_closing_the_camera_leaves_the_call(hass: HomeAssistant):
    with ExitStack() as stack:
        control, session, viewer = await _watched_ring(hass, stack)
        assert await control.pickup()
        control.viewer_closed(viewer)
        _later(hass, 2)
        await hass.async_block_till_done()
        assert not session.stopped  # a short grace for reconnects
        _later(hass, 6)
        await hass.async_block_till_done()
        assert session.stopped and control.stream_session is None


async def test_reopening_the_camera_keeps_the_call(hass: HomeAssistant):
    with ExitStack() as stack:
        control, session, viewer = await _watched_ring(hass, stack)
        control.viewer_closed(viewer)
        control.viewer_opened(object())  # page reload / app back in front
        _later(hass, 10)
        await hass.async_block_till_done()
        assert not session.stopped


async def test_another_viewer_keeps_the_call(hass: HomeAssistant):
    with ExitStack() as stack:
        control, session, viewer = await _watched_ring(hass, stack)
        control.viewer_opened(object())
        control.viewer_closed(viewer)
        _later(hass, 10)
        await hass.async_block_till_done()
        assert not session.stopped


async def test_message_to_the_visitor_finishes_before_leaving(hass: HomeAssistant):
    import time

    with ExitStack() as stack:
        control, session, viewer = await _watched_ring(hass, stack)
        session.playing_until = time.monotonic() + 30
        control.viewer_closed(viewer)
        _later(hass, 10)
        await hass.async_block_till_done()
        assert not session.stopped
        session.playing_until = 0.0
        _later(hass, 40)
        await hass.async_block_till_done()
        assert session.stopped


async def test_say_answers_speaks_and_cleans_up(hass: HomeAssistant):
    import os

    import pytest
    from homeassistant.exceptions import HomeAssistantError

    made: list[str] = []
    seen: dict[str, str] = {}

    async def fake_tts(hass, message, engine=None, language=None):
        from custom_components.fermax_blue import tts_audio

        with patch("homeassistant.components.tts.generate_media_source_id", return_value="media-source://tts/x") as gen, \
                patch("homeassistant.components.tts.async_get_media_source_audio", AsyncMock(return_value=("mp3", b"ID3audio"))):
            path = await tts_audio.async_tts_file(hass, message, engine or "tts.voz", language)
            seen.update(message=gen.call_args.args[1], engine=gen.call_args.kwargs["engine"])
        made.append(path)
        return path

    class Recorder(FakeSession):
        async def send_audio(self, path: str) -> bool:
            self.sent = path
            self.sent_bytes = open(path, "rb").read()
            return self.picked_up

    with ExitStack() as stack:
        _, listener, control = await _setup(hass, stack)
        stack.enter_context(patch("custom_components.fermax_blue.streaming.FermaxStreamSession", Recorder))
        stack.enter_context(patch("custom_components.fermax_blue.push.async_grab_frame", AsyncMock(return_value=None)))
        stack.enter_context(patch("custom_components.fermax_blue.camera.async_tts_file", fake_tts))
        camera = next(s.entity_id for s in hass.states.async_all("camera"))

        with pytest.raises(HomeAssistantError):  # nothing ringing
            await hass.services.async_call(DOMAIN, "say", {"entity_id": camera, "message": "Hola"}, blocking=True)
        assert made and not os.path.exists(made[-1])  # no file left behind

        listener._on_push({"data": _push("Call", "room-11")}, "0:13", None)
        await hass.services.async_call(
            DOMAIN, "say", {"entity_id": camera, "message": "Déjelo en el buzón", "tts_entity": "tts.google_es"},
            blocking=True,
        )
        session = FakeSession.instances[-1]
        assert session.picked_up and session.sent_bytes == b"ID3audio"
        assert seen == {"message": "Déjelo en el buzón", "engine": "tts.google_es"}
        assert not os.path.exists(session.sent)


async def test_camera_tells_when_somebody_is_watching(hass: HomeAssistant):
    with ExitStack() as stack:
        _, _, control = await _setup(hass, stack)
        camera = next(s.entity_id for s in hass.states.async_all("camera"))
        assert hass.states.get(camera).attributes["mirando"] is False
        first, second = object(), object()
        control.viewer_opened(first)
        control.viewer_opened(second)
        await hass.async_block_till_done()
        assert hass.states.get(camera).attributes["mirando"] is True
        control.viewer_closed(first)
        await hass.async_block_till_done()
        assert hass.states.get(camera).attributes["mirando"] is True
        control.viewer_closed(second)
        await hass.async_block_till_done()
        assert hass.states.get(camera).attributes["mirando"] is False
        await control.async_stop()
        control._clear_session()


def test_call_transports_never_use_stun():
    """Without iceServers=[] aiortc asks a public STUN server: up to 5 s lost per transport."""
    import ast
    from pathlib import Path

    from custom_components.fermax_blue import const

    found = 0
    for name in ("live.py", "streaming.py"):
        tree = ast.parse((Path(const.__file__).parent / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") in (
                "createRecvTransport", "createSendTransport",
            ):
                servers = {k.arg: ast.unparse(k.value) for k in node.keywords}.get("iceServers")
                assert servers == "[]", f"{name}:{node.lineno}"
                found += 1
    assert found == 4
