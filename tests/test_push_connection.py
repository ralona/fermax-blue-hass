"""The doorbell connection comes back by itself (firebase-messaging gives up for good)."""
from __future__ import annotations

import asyncio
from contextlib import ExitStack
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from firebase_messaging import FcmPushClient
from firebase_messaging.fcmpushclient import FcmPushClientConfig, LoginResponse
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.fermax_blue.const import DOMAIN
from custom_components.fermax_blue.push import FermaxPushListener

from .test_push import PAIRINGS, FakePushClient, _patches

SENSOR = "binary_sensor.fermax_blue_doorbell_connection"
CREDENTIALS = {
    "gcm": {"android_id": "1", "security_token": "2", "app_id": "x"},
    "fcm": {"registration": {"token": "fcm-token"}},
    "keys": {},
}


class ScriptedClient(FakePushClient):
    """`up` says whether the clients created from now on connect."""

    up = True
    created: list["ScriptedClient"] = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.args = args
        self.received = kwargs.get("received_persistent_ids")
        self.checkins = 0
        self.state = False
        self.stopped = False
        ScriptedClient.created.append(self)

    async def checkin_or_register(self):
        self.checkins += 1
        return "fcm-token"

    async def start(self):
        self.state = ScriptedClient.up
        self.tasks = [asyncio.create_task(asyncio.sleep(3600))]

    async def stop(self):
        self.stopped = True

    def is_started(self):
        return self.state


@pytest.fixture
async def account(hass: HomeAssistant):
    ScriptedClient.up, ScriptedClient.created = True, []
    entry = MockConfigEntry(domain=DOMAIN, data={"email": "a@b.c", "password": "x"}, unique_id="a@b.c")
    entry.add_to_hass(hass)
    with ExitStack() as stack:
        for p in _patches(live=False):
            stack.enter_context(p)
        stack.enter_context(patch("custom_components.fermax_blue.push.FcmPushClient", ScriptedClient))
        yield entry
        await hass.config_entries.async_unload(entry.entry_id)


class Clock:
    def __init__(self, hass: HomeAssistant, freezer) -> None:
        self.hass, self.freezer, self.now = hass, freezer, dt_util.utcnow()

    async def forward(self, seconds: int) -> None:
        """In steps of the watchdog, as time really goes by."""
        for _ in range(seconds // 10):
            self.now += timedelta(seconds=10)
            self.freezer.move_to(self.now)
            async_fire_time_changed(self.hass, self.now)
            await self.hass.async_block_till_done(wait_background_tasks=False)
            for _ in range(5):  # let the reconnection task run (the clock is frozen)
                await asyncio.sleep(0)


async def test_healthy_connection_is_left_alone(hass: HomeAssistant, account, freezer):
    assert await hass.config_entries.async_setup(account.entry_id)
    assert hass.states.get(SENSOR).state == "off"  # not logged in yet
    await Clock(hass, freezer).forward(3600)
    assert hass.states.get(SENSOR).state == "on"
    assert hass.states.get(SENSOR).attributes["reconexiones"] == 0
    assert len(ScriptedClient.created) == 1


async def test_home_without_name(hass: HomeAssistant, account):
    """Fermax may send `home: null`: the device still needs a name."""
    with patch.dict(PAIRINGS[0], {"home": None}):
        assert await hass.config_entries.async_setup(account.entry_id)
    assert hass.states.get(SENSOR).name == "Fermax Blue Home Doorbell connection"


async def test_dead_client_is_replaced_without_reloading(hass: HomeAssistant, account, freezer):
    assert await hass.config_entries.async_setup(account.entry_id)
    clock = Clock(hass, freezer)
    await clock.forward(20)
    image = next(s.entity_id for s in hass.states.async_all("image"))
    changes = []
    hass.bus.async_listen("state_changed", lambda e: changes.append(e.data["entity_id"]))

    first = ScriptedClient.created[0]
    first.persistent_ids = ["0:1%abc"]
    first.credentials = CREDENTIALS
    first.state = False
    await clock.forward(10)
    assert hass.states.get(SENSOR).state == "off"
    await clock.forward(110)
    assert len(ScriptedClient.created) == 1  # it may still recover by itself
    await clock.forward(20)
    assert len(ScriptedClient.created) == 2
    assert first.stopped and first.tasks[0].cancelled()
    assert ScriptedClient.created[1].args[2] == CREDENTIALS
    assert ScriptedClient.created[1].received == ["0:1%abc"]
    assert ScriptedClient.created[1].checkins == 0
    assert hass.states.get(SENSOR).state == "on"
    assert hass.states.get(SENSOR).attributes["reconexiones"] == 1
    assert image not in changes  # the photo does not flicker

    # and calls arrive through the new client
    integration = "custom_components.fermax_blue.fermax_integration.FermaxBlueIntegration"
    with patch(f"{integration}.ack_call", AsyncMock()):
        ScriptedClient.created[1].push({"FermaxNotificationType": "Call", "DeviceId": "203439395942500600520044"})
        await hass.async_block_till_done()
    event = hass.states.async_all("event")[0]
    assert event.attributes["event_type"] == "ring"


async def test_short_cut_recovered_by_the_library(hass: HomeAssistant, account, freezer):
    assert await hass.config_entries.async_setup(account.entry_id)
    clock = Clock(hass, freezer)
    await clock.forward(20)
    for _ in range(5):  # separate cuts do not add up
        ScriptedClient.created[0].state = False
        await clock.forward(60)
        ScriptedClient.created[0].state = True
        await clock.forward(60)
    assert len(ScriptedClient.created) == 1
    assert hass.states.get(SENSOR).attributes["reconexiones"] == 0


async def test_dead_task_counts_as_down(hass: HomeAssistant, account, freezer):
    assert await hass.config_entries.async_setup(account.entry_id)
    clock = Clock(hass, freezer)
    await clock.forward(20)
    ScriptedClient.created[0].tasks[0].cancel()  # says it is started, nobody reads
    await clock.forward(150)
    assert len(ScriptedClient.created) == 2
    assert hass.states.get(SENSOR).state == "on"


async def test_long_outage_waits_longer_then_checks_in(hass: HomeAssistant, account, freezer):
    assert await hass.config_entries.async_setup(account.entry_id)
    clock = Clock(hass, freezer)
    await clock.forward(20)
    ScriptedClient.up = False
    ScriptedClient.created[0].state = False
    start, attempts = clock.now, []
    for _ in range(360):  # an hour
        before = len(ScriptedClient.created)
        await clock.forward(10)
        if len(ScriptedClient.created) > before:
            attempts.append(round((clock.now - start).total_seconds() / 60))
    assert attempts == [2, 6, 11, 16, 21, 26, 31, 36, 41, 46, 51, 56]
    assert [c.checkins for c in ScriptedClient.created[1:]] == [0, 0] + [1] * 10
    ScriptedClient.up = True
    await clock.forward(600)
    assert hass.states.get(SENSOR).state == "on"
    assert hass.states.get(SENSOR).attributes["reconexiones"] == 1


async def test_nothing_starts_again_after_unload(hass: HomeAssistant, account, freezer):
    assert await hass.config_entries.async_setup(account.entry_id)
    clock = Clock(hass, freezer)
    await clock.forward(20)
    assert await hass.config_entries.async_unload(account.entry_id)
    assert ScriptedClient.created[0].tasks[0].cancelled()
    await clock.forward(1200)
    assert len(ScriptedClient.created) == 1


async def test_failure_at_startup_keeps_trying(hass: HomeAssistant, account, freezer):
    """Doors work meanwhile, the sensor stays off, and it reloads once it can."""
    with patch.object(ScriptedClient, "checkin_or_register", AsyncMock(side_effect=RuntimeError("down"))):
        assert await hass.config_entries.async_setup(account.entry_id)
        clock = Clock(hass, freezer)
        states = []
        hass.bus.async_listen("state_changed", lambda e: states.append(e.data["entity_id"]))
        assert hass.states.get(SENSOR).state == "off"
        assert hass.states.async_all("button")
        await clock.forward(600)
        assert SENSOR not in states
    await clock.forward(150)
    await hass.async_block_till_done()
    await clock.forward(20)
    assert hass.states.get(SENSOR).state == "on"


class _Writer:
    def write(self, _data):
        """Nothing to send to."""

    async def drain(self):
        """Nothing to send to."""

    def close(self):
        """Nothing to close."""

    async def wait_closed(self):
        """Nothing to close."""


def _logged_in() -> asyncio.StreamReader:
    reader = asyncio.StreamReader()
    body = LoginResponse(id="1").SerializeToString()
    reader.feed_data(bytes([41, 3]) + FcmPushClient._encode_varint32(len(body)) + body)
    return reader


def _closed() -> asyncio.StreamReader:
    reader = asyncio.StreamReader()
    reader.feed_eof()
    return reader


@pytest.mark.parametrize("failure", ["no_network_at_start", "failed_reconnects", "errors_in_a_row", "silent_login"])
async def test_real_client_recovers(hass: HomeAssistant, failure: str):
    """The real firebase-messaging client, with a scripted server instead of Google."""
    calls = 0
    network_back = False

    async def open_connection(**_kwargs):
        nonlocal calls
        calls += 1
        if network_back:
            return _logged_in(), _Writer()
        if failure == "silent_login":
            return asyncio.StreamReader(), _Writer()
        if failure == "errors_in_a_row":
            return _closed(), _Writer()
        if failure == "failed_reconnects" and calls == 1:
            reader = _logged_in()
            asyncio.get_running_loop().call_later(0.05, reader.feed_eof)
            return reader, _Writer()
        raise OSError("no network")

    def client(*args, **kwargs):
        fast = FcmPushClientConfig(
            start_seconds_before_retry_connect=0.001, reset_interval=0.001, monitor_interval=0.01
        )
        new = FcmPushClient(*args, config=fast, **kwargs)
        new.credentials = CREDENTIALS
        new.checkin_or_register = AsyncMock(return_value="fcm-token")
        new._open_connection = open_connection
        return new

    with patch("custom_components.fermax_blue.push.FcmPushClient", client), \
         patch("custom_components.fermax_blue.push.async_live_available", AsyncMock(return_value=False)):
        integration = AsyncMock()
        listener = FermaxPushListener(hass, integration, "entry")
        await listener.async_start()
        await asyncio.sleep(0.3)
        assert not listener._client.is_started()
        given_up = calls
        network_back = True
        await asyncio.sleep(0.3)
        assert calls == given_up  # the library alone never tries again

        now = dt_util.utcnow()
        for seconds in (0, 121):
            listener._watch_connection(now + timedelta(seconds=seconds))
        await asyncio.sleep(0.2)
        listener._watch_connection(now + timedelta(seconds=130))
        assert listener.connected
        assert listener.reconnections == 1
        await listener.async_stop()
        assert all(task.done() for task in listener._client.tasks)
