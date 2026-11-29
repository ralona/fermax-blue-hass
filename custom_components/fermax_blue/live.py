"""Snapshot from the live video of a ringing call (mediasoup over socket.io).

Joins the call room as a viewer only — never `pickup` nor `hang_up` — so the
monitor and the phones keep ringing. Measured live: frame ~3-4.5 s after the ring.

The WebRTC stack (aiortc, pymediasoup, python-socketio) is optional: it is
installed when the integration starts and, if that fails, the photo falls back
to the call registry (available when the call ends).
"""
from __future__ import annotations

import asyncio
import io
import logging
import time
from typing import Any

from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

SIGNALING_VERSION = "0.8.2"
LIVE_REQUIREMENTS = [
    "python-socketio[asyncio_client]>=5.12.0",
    "pymediasoup==1.5.0",
    "aiortc==1.16.0",
]
MAX_FRAMES = 8         # first decoded frames can be flat grey: take the first real one
MIN_STDDEV = 8.0       # below this the frame is (almost) uniform
FRAME_TIMEOUT = 10.0   # s per frame
TOTAL_TIMEOUT = 20.0   # s for the whole snapshot


async def async_live_available(hass: HomeAssistant) -> bool:
    """Install the optional WebRTC stack. False if it cannot be used."""
    from homeassistant.requirements import async_process_requirements

    try:
        await async_process_requirements(hass, "fermax_blue.live", LIVE_REQUIREMENTS)
        await hass.async_add_executor_job(_import_stack)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning(
            "Fermax Blue: live-video snapshot unavailable (%s); "
            "the visitor photo will arrive when the call ends", err,
        )
        return False
    return True


def _import_stack() -> None:
    import aiortc  # noqa: F401
    import pymediasoup  # noqa: F401
    import socketio  # noqa: F401


def _to_jpeg(frame: Any, force: bool) -> bytes | None:
    """JPEG of *frame*, or None if it is a flat placeholder (unless *force*)."""
    from PIL import ImageStat

    image = frame.to_image()
    if not force and ImageStat.Stat(image.convert("L")).stddev[0] < MIN_STDDEV:
        return None
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


async def async_grab_frame(
    hass: HomeAssistant, signaling_url: str, room_id: str, fcm_token: str, oauth_token: str,
    timings: dict[str, float] | None = None,
) -> bytes | None:
    """Return a JPEG from the live preview of *room_id*, or None.

    *timings* (optional) receives the elapsed seconds of each step, for tuning.
    """
    marks = timings if timings is not None else {}
    try:
        return await asyncio.wait_for(
            _grab(hass, signaling_url, room_id, fcm_token, oauth_token, marks), TOTAL_TIMEOUT
        )
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Live snapshot for %s failed: %r", room_id, err)
        return None


async def _grab(
    hass: HomeAssistant, signaling_url: str, room_id: str, fcm_token: str, oauth_token: str,
    marks: dict[str, float],
) -> bytes | None:
    import socketio
    from pymediasoup import AiortcHandler, Device
    from pymediasoup.models.transport import DtlsParameters, IceCandidate, IceParameters
    from pymediasoup.rtp_parameters import RtpCapabilities, RtpParameters

    start = time.monotonic()

    def mark(step: str) -> None:
        marks[step] = round(time.monotonic() - start, 2)

    sio = socketio.AsyncClient(logger=False, engineio_logger=False)
    transport = None
    try:
        await sio.connect(signaling_url, transports=["websocket"])
        mark("socket")
        joined = await sio.call("join_call", {
            "roomId": room_id,
            "appToken": fcm_token,
            "fermaxOauthToken": oauth_token,
            "protocolVersion": SIGNALING_VERSION,
        }, timeout=15)
        if not isinstance(joined, dict) or "error" in joined or not joined.get("result"):
            _LOGGER.debug("join_call refused for %s: %s", room_id, str(joined)[:200])
            return None
        mark("sala")
        room = joined["result"]
        if not room.get("producerIdVideo"):
            return None

        device = Device(handlerFactory=AiortcHandler.createFactory(tracks=[]))
        await device.load(RtpCapabilities(**room["routerRtpCapabilities"]))
        video = room["recvTransportVideo"]
        transport = device.createRecvTransport(
            id=video["id"],
            iceParameters=IceParameters(**video["iceParameters"]),
            iceCandidates=[IceCandidate(**c) for c in video["iceCandidates"]],
            dtlsParameters=DtlsParameters(**video["dtlsParameters"]),
            # No STUN: Fermax's mediasoup is ICE-lite with public candidates, so host
            # candidates are enough. aiortc's default (stun.l.google.com) is queried on
            # every interface and cost ~3-4 s on a Home Assistant host (many docker NICs).
            iceServers=[],
        )

        @transport.on("connect")
        async def _on_connect(dtls: DtlsParameters) -> None:
            await sio.call("transport_connect", {
                "transportId": video["id"],
                "dtlsParameters": dtls.model_dump(exclude_none=True),
            }, timeout=10)

        consumed = await sio.call("transport_consume", {
            "transportId": video["id"],
            "producerId": room["producerIdVideo"],
            "rtpCapabilities": device.rtpCapabilities.model_dump(exclude_none=True),
        }, timeout=10)
        if not isinstance(consumed, dict) or "error" in consumed:
            _LOGGER.debug("transport_consume refused for %s: %s", room_id, str(consumed)[:200])
            return None
        consumed = consumed["result"]
        consumer = await transport.consume(
            id=consumed["id"],
            producerId=consumed["producerId"],
            kind=consumed["kind"],
            rtpParameters=RtpParameters(**consumed["rtpParameters"]),
        )
        mark("consumo")
        for index in range(MAX_FRAMES):
            frame = await asyncio.wait_for(consumer.track.recv(), FRAME_TIMEOUT)
            if index == 0:
                mark("primer_fotograma")
            jpeg = await hass.async_add_executor_job(_to_jpeg, frame, index == MAX_FRAMES - 1)
            if jpeg:
                mark("foto")
                marks["fotogramas"] = index + 1
                return jpeg
        return None
    finally:
        if transport is not None:
            try:
                await transport.close()
            except Exception:  # noqa: BLE001
                pass
        if sio.connected:
            # Leave silently: hang_up on a ringing call would end it for everyone.
            await sio.disconnect()
