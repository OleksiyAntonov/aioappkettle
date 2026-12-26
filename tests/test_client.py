# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""TCP client tests.

Covers FR-LIB-002, FR-LIB-004, FR-LIB-005, FR-LIB-009,
FR-LIB-018..020, SR-003..005, SR-008 and SR-012.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import suppress
import logging
from typing import Any
from unittest.mock import patch

import pytest

from aioappkettle import (
    AppKettleClient,
    AppKettleCommandRejectedError,
    AppKettleConnectionError,
    AppKettleIdentityError,
    AppKettleProtocolError,
    AppKettleTimeoutError,
    DiscoveryReply,
    KettleState,
    ProtocolEvent,
    build_across,
    parse_across,
)
from aioappkettle.frame import decode_frame, encode_frame

# Loopback-only TCP server; pytest-socket blocks all other sockets (SR-009).
pytestmark = pytest.mark.usefixtures("socket_enabled")

type Handler = Callable[[asyncio.StreamReader, asyncio.StreamWriter], Coroutine[Any, Any, None]]


@pytest.fixture
async def serve() -> AsyncIterator[Callable[[Handler], Coroutine[Any, Any, int]]]:
    servers: list[asyncio.Server] = []

    async def _start(handler: Handler) -> int:
        server = await asyncio.start_server(handler, "127.0.0.1", 0)
        servers.append(server)
        return int(server.sockets[0].getsockname()[1])

    yield _start
    for server in servers:
        server.close()
        await server.wait_closed()


class FakeKettle:
    """Loopback kettle: sends an INIT frame, then answers by API code."""

    def __init__(
        self,
        replies: dict[str, bytes],
        *,
        init: bool = True,
        startup_status: bytes | None = None,
    ) -> None:
        self.replies = replies
        self.init = init
        self.startup_status = startup_status
        self.requests: list[tuple[str, bytes]] = []
        self.keep_connect: list[bytes] = []
        self.writer: asyncio.StreamWriter | None = None
        self.closed = asyncio.Event()
        self.handshake_received = asyncio.Event()
        self.request_received = asyncio.Event()
        self.keep_warm_received = asyncio.Event()

    async def handler(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.writer = writer
        self.keep_connect.append(await reader.readuntil(b"&&"))
        self.handshake_received.set()
        if self.init:
            response = b"##000bKeepConnect&&" + across_frame("A4", b"\x00")
            if self.startup_status is not None:
                response += across_frame("36", self.startup_status, serial=99)
            writer.write(response)
            await writer.drain()
        try:
            while True:
                request = parse_across(decode_frame(await reader.readuntil(b"&&"))["data2"])
                self.requests.append((request.api, request.content))
                self.request_received.set()
                if request.api == "4A":
                    self.keep_warm_received.set()
                if request.api not in self.replies:
                    continue
                # Unrelated frames first: no data3, another API, then the reply split.
                reply = across_frame(
                    request.api,
                    self.replies[request.api],
                    serial=request.serial if request.api in {"36", "45"} else 1,
                )
                writer.write(encode_frame({"x": 1}) + across_frame("A4", b"\x00"))
                writer.write(reply[:4])
                await writer.drain()
                writer.write(reply[4:])
                await writer.drain()
        except asyncio.IncompleteReadError:
            writer.close()
            self.closed.set()


def across_frame(api: str, content: bytes, imei: str | None = "123", *, serial: int = 1) -> bytes:
    payload: dict[str, str] = {"data3": _response_across(api, serial, content)}
    if imei is not None:
        payload["imei"] = imei
    return encode_frame(payload)


def _response_across(api: str, serial: int, content: bytes) -> str:
    """Build a synthetic reply, including response APIs outside the request allowlist."""
    message = b"\x00\x00" + bytes(6) + bytes([serial, int(api, 16)]) + b"\x00\x00" + content
    stuffed = (len(message) + 1).to_bytes(2, "big") + message
    stuffed = stuffed.replace(b"\xaa", b"\xaa\x55")
    checksum = bytes([(sum(stuffed) ^ 0xFF) & 0xFF])
    return (b"\xaa" + stuffed + checksum.replace(b"\xaa", b"\xaa\x55")).hex().upper()


STANDBY_STATUS = bytes.fromhex("00020000146400000000")
HEATING_STATUS = bytes.fromhex("C8000400001a6402290000")
OFF_BASE_STATUS = bytes.fromhex("00000000106400000000")
READY_60_STATUS = bytes.fromhex("000300003c6402290000")
READY_59_STATUS = bytes.fromhex("000300003b6402290000")
STANDBY_66_STATUS = bytes.fromhex("00020000426402290000")
ACK = b"\xc8"


@pytest.mark.parametrize("persistent", [False, True])
@pytest.mark.parametrize("name", ["Test-Name", "A", "A" * 32, "ä" * 16])
async def test_set_name_is_verified_and_private(
    serve: Any, caplog: pytest.LogCaptureFixture, persistent: bool, name: str
) -> None:
    """FR-LIB-019: one literal UTF-8 write, matching ACK and exact read-back."""
    kettle = FakeKettle({"45": ACK + b"private-reply", "36": HEATING_STATUS})
    client = await _client(serve, kettle)
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=100)
    client.set_protocol_queue(queue)
    caplog.set_level(logging.DEBUG, logger="aioappkettle.client")
    reply = DiscoveryReply(
        "127.0.0.1",
        ('123#x#y#V1#z#w#{"AP_ssid":"' + name + '"}').encode("utf-8"),
    )
    with (
        patch("aioappkettle.client.async_probe_host", return_value=reply) as probe,
        patch("aioappkettle.client._NAME_READ_BACK_DELAY", 0),
    ):
        async with client:
            if persistent:
                await client.async_connect(lambda _: None, lambda _: None)
                await client.async_get_status()
            info = await client.async_set_name(name)
    assert info.name == name
    encoded = name.encode("utf-8")
    assert [item for item in kettle.requests if item[0] == "45"] == [
        ("45", bytes([4, len(encoded)]) + encoded)
    ]
    probe.assert_awaited_once_with(client.host, client.timeout)
    assert len(kettle.keep_connect) == 1
    if len(name) > 1:
        assert name not in caplog.text
        assert encoded.hex() not in caplog.text
    assert "private-reply" not in caplog.text
    assert b"private-reply".hex() not in caplog.text
    events = []
    while not queue.empty():
        events.append(queue.get_nowait())
    if len(name) > 1:
        assert name not in repr(events)


@pytest.mark.parametrize("name", ["", " A", "A ", "A\nB", "A" * 33, "ä" * 16 + "A", "\ud800"])
async def test_invalid_name_is_rejected_before_io(name: str) -> None:
    """FR-LIB-019: count UTF-8 bytes, not characters, and never truncate."""
    client = AppKettleClient("192.0.2.20", "TEST-1234")
    with (
        patch("aioappkettle.client.asyncio.open_connection") as connect,
        patch("aioappkettle.client.async_probe_host") as probe,
        pytest.raises(AppKettleCommandRejectedError),
    ):
        await client.async_set_name(name)
    connect.assert_not_called()
    probe.assert_not_called()


@pytest.mark.parametrize("persistent", [False, True])
async def test_name_wrong_serial_cannot_confirm_write(serve: Any, persistent: bool) -> None:
    """FR-LIB-019: a C8 for another serial is ignored, with no write retry."""
    received: list[str] = []

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await reader.readuntil(b"&&")
            writer.write(across_frame("A4", b""))
            await writer.drain()
            request = parse_across(decode_frame(await reader.readuntil(b"&&"))["data2"])
            received.append(request.api)
            writer.write(across_frame("45", ACK, serial=request.serial + 1))
            await writer.drain()
            await reader.read()
        finally:
            writer.close()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), timeout=0.05)
    with patch("aioappkettle.client.async_probe_host") as probe:
        async with client:
            if persistent:
                await client.async_connect(lambda _: None, lambda _: None)
            with pytest.raises(AppKettleTimeoutError):
                await client.async_set_name("Test-1")
    assert received == ["45"]
    probe.assert_not_called()


@pytest.mark.parametrize("name", ["Other", None])
async def test_name_readback_mismatch_is_not_success(serve: Any, name: str | None) -> None:
    """FR-LIB-019: accepted but unverified state is an explicit error."""
    kettle = FakeKettle({"45": ACK})
    client = await _client(serve, kettle)
    details = "{}" if name is None else '{"AP_ssid":"' + name + '"}'
    reply = DiscoveryReply("127.0.0.1", ("123#x#y#V1#z#w#" + details).encode())
    with (
        patch("aioappkettle.client.async_probe_host", return_value=reply),
        patch("aioappkettle.client._NAME_READ_BACK_DELAY", 0),
    ):
        async with client:
            with pytest.raises(AppKettleProtocolError, match="read-back"):
                await client.async_set_name("Test-1")
    assert kettle.requests == [("45", b"\x04\x06Test-1")]


async def test_name_rejection_does_not_probe_or_retry(serve: Any) -> None:
    """FR-LIB-019: a negative ACK is surfaced without automatic restoration."""
    kettle = FakeKettle({"45": b"\x00"})
    client = await _client(serve, kettle)
    with patch("aioappkettle.client.async_probe_host") as probe:
        async with client:
            with pytest.raises(AppKettleCommandRejectedError):
                await client.async_set_name("Test-1")
    assert kettle.requests == [("45", b"\x04\x06Test-1")]
    probe.assert_not_called()


async def test_name_discovery_timeout_does_not_retry_write(serve: Any) -> None:
    """FR-LIB-019: an accepted write without discovery is not verified success."""
    kettle = FakeKettle({"45": ACK})
    client = await _client(serve, kettle)
    with (
        patch("aioappkettle.client.async_probe_host", return_value=None) as probe,
        patch("aioappkettle.client._NAME_READ_BACK_DELAY", 0),
    ):
        async with client:
            with pytest.raises(AppKettleTimeoutError):
                await client.async_set_name("Test-1")
    assert kettle.requests == [("45", b"\x04\x06Test-1")]
    probe.assert_awaited_once_with(client.host, client.timeout)


async def _client(serve: Any, kettle: FakeKettle, client_timeout: float = 2) -> AppKettleClient:
    return AppKettleClient(
        "127.0.0.1", "123", port=await serve(kettle.handler), timeout=client_timeout
    )


async def test_get_status(serve: Any) -> None:
    kettle = FakeKettle({"36": HEATING_STATUS})
    async with await _client(serve, kettle) as client:
        status = await client.async_get_status()
    assert status.state is KettleState.HEATING
    assert status.on_base is True
    assert status.water_level_raw == 0x229
    assert kettle.keep_connect == [b"##000bKeepConnect&&"]
    assert kettle.requests == [("36", b"")]


async def test_overlong_status_is_logged_and_does_not_change_base_position(serve: Any) -> None:
    """Malformed status padding cannot overwrite the last confirmed base position."""
    malformed_status = b"\xc8" + STANDBY_STATUS + b"\x00"
    kettle = FakeKettle({"36": STANDBY_STATUS}, startup_status=malformed_status)
    client = AppKettleClient(
        "127.0.0.1", "123", port=await serve(kettle.handler), timeout=2, on_base=True
    )
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=100)
    client.set_protocol_queue(queue)

    status = await client.async_get_status()

    assert status.state is KettleState.STANDBY
    assert status.on_base is True
    assert status.temperature_c == 20
    events = [queue.get_nowait() for _ in range(queue.qsize())]
    malformed = [event for event in events if event.event == "malformed_status_length"]
    assert len(malformed) == 1
    assert malformed[0].data == {
        "content_bytes": 12,
        "status_bytes": 11,
        "content_hex": malformed_status.hex(),
    }


def test_status_sequence_keeps_off_base_through_standby_until_reseated() -> None:
    """FR-LIB-004: standby after removal keeps readings unknown until reseating."""
    client = AppKettleClient("127.0.0.1", "123")

    off_base = client._parse_status(OFF_BASE_STATUS)
    assert off_base.on_base is False

    removed_standby = client._parse_status(STANDBY_STATUS)
    assert removed_standby.state is KettleState.STANDBY
    assert removed_standby.on_base is False
    assert removed_standby.temperature_c is None
    assert removed_standby.water_level_raw is None

    empty_ready = client._parse_status(bytes.fromhex("00030000206400000000"))
    assert empty_ready.state is KettleState.READY
    assert empty_ready.on_base is True
    assert empty_ready.temperature_c == 32
    assert empty_ready.water_level_raw == 0

    seated_standby = client._parse_status(STANDBY_STATUS)
    assert seated_standby.on_base is True
    assert seated_standby.temperature_c == 20
    assert seated_standby.water_level_raw == 0


@pytest.mark.parametrize(
    ("on_base", "temperature_c"),
    [(True, 20), (False, None), (None, None)],
)
def test_seeded_position_applies_to_standby_until_established(
    on_base: bool | None, temperature_c: int | None
) -> None:
    """FR-LIB-004: a seeded position is used for standby until a status confirms one."""
    client = AppKettleClient("127.0.0.1", "123", on_base=on_base)

    standby = client._parse_status(STANDBY_STATUS)
    assert standby.on_base is on_base
    assert standby.temperature_c == temperature_c

    assert client._parse_status(OFF_BASE_STATUS).on_base is False
    assert client._parse_status(STANDBY_STATUS).on_base is False


async def test_persistent_status_pushes_keep_base_position_context(serve: Any) -> None:
    """FR-LIB-004: pushed code 2 retains the position from prior status frames."""
    updates = []
    received = asyncio.Event()
    errors = []
    statuses = [
        OFF_BASE_STATUS,
        STANDBY_STATUS,
        bytes.fromhex("00030000206400000000"),
    ]

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.write(across_frame("A4", b"\x00"))
        await writer.drain()
        for content in statuses:
            writer.write(across_frame("36", content))
        await writer.drain()
        await reader.read()
        writer.close()

    def on_status(status: Any) -> None:
        updates.append(status)
        if len(updates) == len(statuses):
            received.set()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler))
    async with client:
        await client.async_connect(on_status, errors.append)
        await asyncio.wait_for(received.wait(), 1)

    assert [status.state for status in updates] == [
        KettleState.OFF_BASE,
        KettleState.STANDBY,
        KettleState.READY,
    ]
    assert [status.on_base for status in updates] == [False, False, True]
    assert updates[1].temperature_c is None
    assert updates[1].water_level_raw is None
    assert updates[2].temperature_c == 32
    assert updates[2].water_level_raw == 0
    assert errors == []


def _scripted_kettle(
    first: bytes, replies: dict[str, list[bytes]], requests: list[str] | None = None
) -> Callable[[asyncio.StreamReader, asyncio.StreamWriter], Coroutine[Any, Any, None]]:
    """Send ``first`` after KeepConnect, then the frames listed per request API."""

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.write(first)
        await writer.drain()
        try:
            while True:
                request = parse_across(decode_frame(await reader.readuntil(b"&&"))["data2"])
                if requests is not None:
                    requests.append(request.api)
                writer.write(b"".join(replies.get(request.api, [])))
                await writer.drain()
        except asyncio.IncompleteReadError:
            writer.close()

    return handler


async def test_persistent_handshake_uses_handshake_timeout(serve: Any) -> None:
    """FR-LIB-002, FR-LIB-018: a slow first frame fits the separate handshake timeout."""

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        await asyncio.sleep(0.15)
        writer.write(across_frame("A4", b"\x00"))
        await writer.drain()
        with suppress(asyncio.IncompleteReadError):
            await reader.readuntil(b"&&")

    port = await serve(handler)
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=0.05, handshake_timeout=1)
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue()
    client.set_protocol_queue(queue)
    async with client:
        await client.async_connect(lambda _: None, lambda _: None)
        assert client.connected
    events = [queue.get_nowait() for _ in range(queue.qsize())]
    attempt = next(event for event in events if event.event == "connection_attempt")
    assert attempt.data == {"handshake_timeout_s": 1}
    assert any(event.event == "session_ready" for event in events)


async def test_malformed_frames_record_size_and_across_header(serve: Any) -> None:
    """FR-LIB-018: malformed frames are journaled without IMEI or Across content."""
    truncated = "AA000E" + "00" * 8 + "0136"
    malformed_across = encode_frame({"wifi_cmd": "62", "imei": "123", "data3": truncated})
    not_hex = encode_frame({"wifi_cmd": "62", "imei": "123", "data3": "private text"})
    malformed_outer = b"##00zz{}&&"
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00"),
            {
                "36": [
                    malformed_outer,
                    malformed_across,
                    not_hex,
                    across_frame("36", STANDBY_STATUS),
                ]
            },
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=1, on_base=True)
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue()
    client.set_protocol_queue(queue)

    await client.async_get_status()

    events = [queue.get_nowait() for _ in range(queue.qsize())]
    malformed = [event.data for event in events if event.event == "malformed_frame"]
    assert malformed == [
        {"layer": "outer", "frame_bytes": len(malformed_outer)},
        {
            "layer": "across",
            "reason": "Across frame is too short",
            "across_chars": len(truncated),
            "across_header_hex": truncated,
        },
        {
            "layer": "across",
            "reason": "Across data is not hexadecimal",
            "across_chars": len("private text"),
            "across_header_hex": None,
        },
    ]


async def test_off_base_in_ready_frame_is_tracked(serve: Any) -> None:
    """FR-LIB-004: an OFF_BASE status consumed as the ready frame sets the position."""
    port = await serve(
        _scripted_kettle(
            across_frame("36", OFF_BASE_STATUS), {"36": [across_frame("36", STANDBY_STATUS)]}
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2, on_base=True)

    status = await client.async_get_status()

    assert status.state is KettleState.STANDBY
    assert status.on_base is False
    assert status.temperature_c is None


async def test_status_while_awaiting_another_api_is_tracked(serve: Any) -> None:
    """FR-LIB-004: a status skipped by a request for another API still counts."""
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00"),
            {"3A": [across_frame("36", OFF_BASE_STATUS), across_frame("3A", ACK)]},
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2)
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=100)
    client.set_protocol_queue(queue)

    await client.async_stop()

    events = [queue.get_nowait() for _ in range(queue.qsize())]
    assert [event.data["on_base"] for event in events if event.event == "status"] == [False]


@pytest.mark.parametrize("persistent", [False, True])
@pytest.mark.parametrize("command", ["boil", "keep_warm"])
async def test_buffered_off_base_after_status_reply_refuses_command(
    serve: Any, persistent: bool, command: str
) -> None:
    """FR-LIB-004/005: a status received with the reply is applied once and checked."""
    updates: list[Any] = []
    requests: list[str] = []
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00"),
            {"36": [across_frame("36", READY_60_STATUS) + across_frame("36", OFF_BASE_STATUS)]},
            requests,
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2)
    async with client:
        if persistent:
            await client.async_connect(updates.append, lambda _err: None)
        request = client.async_boil(100) if command == "boil" else client.async_keep_warm_start(10)
        with pytest.raises(AppKettleCommandRejectedError):
            await request

    assert requests == ["36"]
    if persistent:
        assert [status.on_base for status in updates] == [True, False]


@pytest.mark.parametrize("persistent", [False, True])
async def test_removal_during_wake_refuses_boil(serve: Any, persistent: bool) -> None:
    """FR-LIB-005: an OFF_BASE status received with the wake ACK stops the boil."""
    requests: list[str] = []
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00"),
            {
                "36": [across_frame("36", READY_60_STATUS)],
                "41": [across_frame("41", ACK) + across_frame("36", OFF_BASE_STATUS)],
            },
            requests,
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2)
    async with client:
        if persistent:
            await client.async_connect(lambda _status: None, lambda _err: None)
        with pytest.raises(AppKettleCommandRejectedError, match="base"):
            await client.async_boil(100)

    assert requests == ["36", "41"]


@pytest.mark.parametrize("command", ["boil", "keep_warm"])
async def test_off_base_beyond_read_chunk_refuses_heating_command(serve: Any, command: str) -> None:
    """FR-LIB-005: status frames beyond one read chunk still guard heating."""
    requests: list[str] = []
    status_burst = b"".join(across_frame("36", READY_60_STATUS) for _ in range(20)) + across_frame(
        "36", OFF_BASE_STATUS
    )
    assert len(status_burst) > 1024
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00"),
            {"36": [status_burst]},
            requests,
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2)
    async with client:
        request = client.async_boil(100) if command == "boil" else client.async_keep_warm_start(10)
        with pytest.raises(AppKettleCommandRejectedError):
            await request

    assert requests == ["36"]


async def test_status_reply_is_not_decoded_twice(serve: Any) -> None:
    """FR-LIB-004: a persistent status request reuses the listener's decoded reply."""
    updates: list[Any] = []
    port = await serve(
        _scripted_kettle(
            across_frame("36", OFF_BASE_STATUS),
            {"36": [across_frame("36", STANDBY_STATUS) + across_frame("36", READY_60_STATUS)]},
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2)
    async with client:
        await client.async_connect(updates.append, lambda _err: None)
        status = await client.async_get_status()

    assert status.state is KettleState.STANDBY
    assert status.on_base is False
    assert [item.state for item in updates] == [KettleState.STANDBY, KettleState.READY]


async def test_position_is_retained_across_sessions(serve: Any) -> None:
    """FR-LIB-004: a standalone session or a lost persistent session keeps the position."""
    port = await serve(
        _scripted_kettle(
            across_frame("36", OFF_BASE_STATUS), {"36": [across_frame("36", OFF_BASE_STATUS)]}
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2)
    assert (await client.async_get_status()).on_base is False
    assert client._on_base is False

    disconnected = asyncio.Event()

    async def drop(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.write(across_frame("36", OFF_BASE_STATUS))
        await writer.drain()
        writer.close()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(drop), timeout=2)
    await client.async_connect(lambda _status: None, lambda _err: disconnected.set())
    await asyncio.wait_for(disconnected.wait(), 1)
    assert client._on_base is False
    await client.async_disconnect()


async def test_imei_probe_keeps_its_position(serve: Any) -> None:
    """FR-LIB-004: a position seen by an IMEI probe of this kettle is retained."""
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00") + across_frame("36", OFF_BASE_STATUS),
            {},
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2, on_base=True)
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=100)
    client.set_protocol_queue(queue)

    assert await client.async_read_imei() == "123"
    assert client._on_base is False
    events = [queue.get_nowait() for _ in range(queue.qsize())]
    assert any(event.event == "status" and event.data["on_base"] is False for event in events)


async def test_imei_probe_restores_position_before_foreign_imei_frame(serve: Any) -> None:
    """FR-LIB-004: a probe ending with a foreign IMEI keeps the previous position."""
    first = (
        across_frame("A4", b"\x00")
        + across_frame("36", READY_60_STATUS)
        + across_frame("A4", b"\x00", imei="999")
    )
    port = await serve(_scripted_kettle(first, {}))
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2, on_base=False)
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=100)
    client.set_protocol_queue(queue)

    assert await client.async_read_imei() == "999"
    assert client._on_base is False
    events = [queue.get_nowait() for _ in range(queue.qsize())]
    assert any(event.event == "status" and event.data["on_base"] is True for event in events)


async def test_imei_probe_closes_socket_if_buffered_status_is_invalid(serve: Any) -> None:
    """A malformed buffered status still closes the standalone probe socket."""
    closed = asyncio.Event()

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.write(across_frame("A4", b"\x00") + across_frame("36", b"\xc8"))
        await writer.drain()
        await reader.read()
        closed.set()
        writer.close()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), timeout=2)

    with pytest.raises(AppKettleProtocolError):
        await client.async_read_imei()
    await asyncio.wait_for(closed.wait(), 1)


async def test_status_from_another_kettle_does_not_change_position(serve: Any) -> None:
    """FR-LIB-004/011: an unverified session ignores another kettle's status."""
    port = await serve(_scripted_kettle(across_frame("36", OFF_BASE_STATUS, imei="999"), {}))
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2, on_base=True)

    assert await client.async_read_imei() == "999"
    assert client._on_base is True


@pytest.mark.parametrize("imei", [None, ""])
async def test_unidentified_first_status_is_not_recorded(serve: Any, imei: str | None) -> None:
    """FR-LIB-004/011: an unidentified first frame cannot update kettle position."""
    port = await serve(_scripted_kettle(across_frame("36", OFF_BASE_STATUS, imei=imei), {}))
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2, on_base=True)
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=100)
    client.set_protocol_queue(queue)

    with pytest.raises(AppKettleIdentityError):
        await client.async_get_status()

    events = [queue.get_nowait() for _ in range(queue.qsize())]
    assert not any(event.event == "status" for event in events)


@pytest.mark.parametrize("imei", [None, ""])
async def test_unidentified_status_does_not_replace_position_in_live_session(
    serve: Any, imei: str | None
) -> None:
    """FR-LIB-004/011: later status frames need the configured kettle's IMEI."""
    updates: list[Any] = []
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00"),
            {"3A": [across_frame("36", OFF_BASE_STATUS, imei=imei), across_frame("3A", ACK)]},
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2, on_base=True)
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=100)
    client.set_protocol_queue(queue)
    async with client:
        await client.async_connect(updates.append, lambda _err: None)
        await client.async_stop()
        assert client._on_base is True

    events = [queue.get_nowait() for _ in range(queue.qsize())]
    assert updates == []
    assert not any(event.event == "status" for event in events)


@pytest.mark.parametrize("extra", [{"imei": ""}, {"app_cmd": "62"}])
async def test_status_identity_exception_requires_valid_push(
    serve: Any, extra: dict[str, str]
) -> None:
    """Only a genuine push from the verified session may omit its IMEI."""
    updates: list[Any] = []
    empty_imei_push = encode_frame(
        {
            "wifi_cmd": "62",
            "data3": build_across("36", 170, OFF_BASE_STATUS),
            **extra,
        }
    )
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00"),
            {"3A": [empty_imei_push, across_frame("3A", ACK)]},
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2, on_base=True)
    async with client:
        await client.async_connect(updates.append, lambda _err: None)
        await client.async_stop()
        assert client._on_base is True

    assert updates == []


@pytest.mark.parametrize("persistent", [False, True])
async def test_unattributed_status_does_not_complete_read(serve: Any, persistent: bool) -> None:
    """FR-LIB-004, FR-LIB-009: only an attributed frame can satisfy API 36."""
    unattributed = encode_frame(
        {"wifi_cmd": "62", "app_cmd": "62", "data3": build_across("36", 99, READY_60_STATUS)}
    )
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00"),
            {"36": [unattributed, across_frame("36", OFF_BASE_STATUS)]},
        )
    )
    updates = []
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=1)
    async with client:
        if persistent:
            await client.async_connect(updates.append, lambda _: None)
        assert (await client.async_get_status()).on_base is False
    assert [status.on_base for status in updates] == ([False] if persistent else [])


@pytest.mark.parametrize("persistent", [False, True])
async def test_protocol_events_are_passive_and_private(serve: Any, persistent: bool) -> None:
    kettle = FakeKettle({"33": b"\xc8\x07private", "42": b"\x00"})
    client = await _client(serve, kettle)
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=100)
    client.set_protocol_queue(queue)
    async with client:
        if persistent:
            await client.async_connect(lambda _: None, lambda _: None)
        assert await client.async_get_device_info_raw() == b"\xc8\x07private"
        with pytest.raises(AppKettleCommandRejectedError):
            await client.async_standby()
    events = []
    while not queue.empty():
        events.append(queue.get_nowait())
    assert kettle.requests == [("33", b""), ("42", b"")]
    assert any(event.event == "request_rejected" for event in events)
    assert [event.data["api"] for event in events if event.event == "request_sent"] == ["33", "42"]
    assert "private" not in repr(events)
    assert "127.0.0.1" not in repr(events)
    assert all("imei" not in event.data and "host" not in event.data for event in events)
    client.set_protocol_queue(None)
    client._record_protocol("detached")
    assert queue.empty()


async def test_protocol_records_every_status_and_silence(serve: Any) -> None:
    kettle = FakeKettle({"36": HEATING_STATUS})
    client = await _client(serve, kettle)
    client.push_timeout = 0.05
    client.timeout = 0.05
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=100)
    client.set_protocol_queue(queue)
    disconnected = asyncio.Event()
    async with client:
        await client.async_connect(lambda _: None, lambda _: disconnected.set())
        await client.async_get_status()
        await client.async_get_status()
        await asyncio.wait_for(disconnected.wait(), 1)
    events = []
    while not queue.empty():
        events.append(queue.get_nowait())
    statuses = [event for event in events if event.event == "status"]
    assert len(statuses) == 3
    assert all(event.data["state"] == "heating" for event in statuses)
    assert any(event.event == "status_timeout" for event in events)
    assert any(event.event == "session_failed" for event in events)
    assert any(event.event == "session_closed" for event in events)
    assert kettle.requests == [("36", b""), ("36", b""), ("36", b"")]


def test_protocol_queue_overflow_is_explicit(caplog: pytest.LogCaptureFixture) -> None:
    client = AppKettleClient("192.0.2.20", "TEST-1234")
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=1)
    client.set_protocol_queue(queue)
    client._record_protocol("first")
    client._record_protocol("second")
    event = queue.get_nowait()
    assert event.event == "events_lost"
    assert event.data["count"] == 2
    assert "capture is incomplete" in caplog.text


@pytest.mark.parametrize("persistent", [False, True])
async def test_device_info_raw(
    serve: Any, caplog: pytest.LogCaptureFixture, persistent: bool
) -> None:
    reply = b"\xc8\x07private"
    kettle = FakeKettle({"33": reply})
    client = await _client(serve, kettle)
    caplog.set_level(logging.DEBUG, logger="aioappkettle.client")
    async with client:
        if persistent:
            await client.async_connect(lambda _: None, lambda _: None)
        assert await client.async_get_device_info_raw() == reply
    assert kettle.requests == [("33", b"")]
    assert reply.hex() not in caplog.text
    assert "private" not in caplog.text


@pytest.mark.parametrize("reply", [b"", b"\x00"])
async def test_device_info_rejected(serve: Any, reply: bytes) -> None:
    kettle = FakeKettle({"33": reply})
    with pytest.raises(AppKettleCommandRejectedError):
        await (await _client(serve, kettle)).async_get_device_info_raw()
    assert kettle.requests == [("33", b"")]


async def test_device_info_decoded(serve: Any) -> None:
    kettle = FakeKettle({"33": b"\xc8\x01x\x0bexample-net\x031.7\x03a\xffb\x041500"})
    info = await (await _client(serve, kettle)).async_get_device_info()
    assert info.wifi_ssid == "example-net"
    assert info.mcu_version == "1.7"
    assert info.rated_power_w == 1500
    assert kettle.requests == [("33", b"")]


async def test_boil_from_standby_wakes_first(serve: Any) -> None:
    kettle = FakeKettle({"36": STANDBY_STATUS, "41": ACK, "39": ACK})
    client = AppKettleClient("127.0.0.1", "123", port=await serve(kettle.handler), on_base=True)
    await client.async_boil(80, keep_warm_min=5)
    assert kettle.requests == [("36", b""), ("41", b""), ("39", bytes([0, 80, 5, 0, 0]))]


async def test_boil_while_heating_skips_wake(serve: Any) -> None:
    kettle = FakeKettle({"36": HEATING_STATUS, "39": ACK})
    await (await _client(serve, kettle)).async_boil(100)
    assert [api for api, _ in kettle.requests] == ["36", "39"]


async def test_boil_off_base_is_refused(serve: Any) -> None:
    kettle = FakeKettle({"36": OFF_BASE_STATUS})
    with pytest.raises(AppKettleCommandRejectedError, match="base"):
        await (await _client(serve, kettle)).async_boil(100)
    assert [api for api, _ in kettle.requests] == ["36"]


async def test_boil_after_off_base_standby_is_refused(serve: Any) -> None:
    kettle = FakeKettle({"36": STANDBY_STATUS})
    client = AppKettleClient(
        "127.0.0.1", "123", port=await serve(kettle.handler), timeout=2, on_base=False
    )

    with pytest.raises(AppKettleCommandRejectedError, match="base"):
        await client.async_boil(100)
    assert [api for api, _ in kettle.requests] == ["36"]


async def test_boil_with_unknown_position_wakes_and_boils(serve: Any) -> None:
    """FR-LIB-005: an unknown position is not refused; the kettle protects itself."""
    kettle = FakeKettle({"36": STANDBY_STATUS, "41": ACK, "39": ACK})
    client = AppKettleClient("127.0.0.1", "123", port=await serve(kettle.handler), timeout=2)

    await client.async_boil(100)
    assert [api for api, _ in kettle.requests] == ["36", "41", "39"]


async def test_boil_nack_wakes_and_retries_once(serve: Any) -> None:
    """FR-LIB-005, SR-004: a rejected 39 is followed by one wake and one retry."""

    class _RejectFirstBoil(dict[str, bytes]):
        boils = 0

        def __getitem__(self, key: str) -> bytes:
            if key == "39":
                self.boils += 1
                return b"\x00\x01" if self.boils == 1 else ACK
            return super().__getitem__(key)

    kettle = FakeKettle(_RejectFirstBoil({"36": READY_60_STATUS, "41": ACK, "39": ACK}))
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=100)
    client = await _client(serve, kettle)
    client.set_protocol_queue(queue)

    await client.async_boil(90)
    assert [api for api, _ in kettle.requests] == ["36", "41", "39", "41", "39"]
    events = [queue.get_nowait().event for _ in range(queue.qsize())]
    assert "boil_retry" in events


async def test_nack_after_retry_is_reported(serve: Any) -> None:
    kettle = FakeKettle({"36": READY_60_STATUS, "41": ACK, "39": b"\x00\x01"})
    with pytest.raises(AppKettleCommandRejectedError, match="START_BOIL") as err:
        await (await _client(serve, kettle)).async_boil(100)
    assert err.value.api == "START_BOIL"
    assert err.value.reply_content == b"\x00\x01"
    assert [api for api, _ in kettle.requests] == ["36", "41", "39", "41", "39"]


@pytest.mark.parametrize(
    ("method", "api"),
    [
        ("async_stop", "3A"),
        ("async_standby", "42"),
    ],
)
async def test_simple_commands(serve: Any, method: str, api: str) -> None:
    kettle = FakeKettle({api: ACK})
    await getattr(await _client(serve, kettle), method)()
    assert kettle.requests == [(api, b"")]


@pytest.mark.parametrize("duration", [1, 15, 30])
async def test_keep_warm_start_sends_duration_only(serve: Any, duration: int) -> None:
    kettle = FakeKettle({"36": READY_60_STATUS, "4A": ACK})
    await (await _client(serve, kettle)).async_keep_warm_start(duration)
    assert kettle.requests == [("36", b""), ("4A", bytes([duration]))]


async def test_keep_warm_uses_status_pushed_during_new_connection(serve: Any) -> None:
    """FR-LIB-005: use a fresh handshake push instead of making a redundant API 36 read."""
    kettle = FakeKettle({"4A": ACK}, startup_status=READY_60_STATUS)
    await (await _client(serve, kettle)).async_keep_warm_start(3)
    assert kettle.requests == [("4A", b"\x03")]


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (READY_59_STATUS, "keep_warm_temperature_required"),
        (OFF_BASE_STATUS, "keep_warm_temperature_required"),
        (STANDBY_66_STATUS, "keep_warm_standby"),
    ],
)
async def test_keep_warm_rejects_status_before_command(
    serve: Any, status: bytes, reason: str
) -> None:
    kettle = FakeKettle({"36": status, "4A": ACK})
    with pytest.raises(AppKettleCommandRejectedError) as err:
        await (await _client(serve, kettle)).async_keep_warm_start(3)
    assert err.value.api == "START_KEEP_WARM"
    assert err.value.reason == reason
    assert err.value.reply_content is None
    assert kettle.requests == [("36", b"")]


async def test_keep_warm_checks_newest_pushed_status_without_reading(serve: Any) -> None:
    """FR-LIB-005: a live session rejects on its newest push, without API 36."""
    kettle = FakeKettle({"36": READY_60_STATUS, "4A": ACK})
    updates: list[Any] = []
    pushed = asyncio.Event()

    def on_status(status: Any) -> None:
        updates.append(status)
        if status.temperature_c == 59:
            pushed.set()

    client = await _client(serve, kettle)
    async with client:
        await client.async_connect(on_status, lambda _: None)
        assert (await client.async_get_status()).temperature_c == 60
        assert kettle.writer is not None
        kettle.writer.write(
            encode_frame({"wifi_cmd": "62", "data3": build_across("36", 99, READY_59_STATUS)})
        )
        await asyncio.wait_for(pushed.wait(), 1)
        with pytest.raises(AppKettleCommandRejectedError, match="temperature"):
            await client.async_keep_warm_start(3)
        assert client.connected
    assert kettle.requests == [("36", b"")]


async def test_keep_warm_after_push_answered_status_keeps_session(serve: Any) -> None:
    """FR-LIB-005: keep-warm uses the pushed status instead of forcing a reconnect.

    Regression: an API 36 answered only by a push left a possible late reply,
    so keep-warm start replaced the session before sending 4A.
    """
    connections = 0
    requests: list[tuple[int, str]] = []
    pushed = asyncio.Event()

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal connections
        connections += 1
        connection = connections
        await reader.readuntil(b"&&")
        writer.write(across_frame("A4", b"\x00"))
        await writer.drain()
        try:
            while True:
                request = parse_across(decode_frame(await reader.readuntil(b"&&"))["data2"])
                requests.append((connection, request.api))
                if request.api == "36":
                    writer.write(
                        encode_frame(
                            {"wifi_cmd": "62", "data3": build_across("36", 170, READY_60_STATUS)}
                        )
                    )
                else:
                    writer.write(across_frame(request.api, ACK, serial=request.serial))
                await writer.drain()
        except asyncio.IncompleteReadError:
            writer.close()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), on_base=True)
    async with client:
        await client.async_connect(lambda _: pushed.set(), lambda _: None)
        assert (await client.async_get_status()).temperature_c == 60
        await asyncio.wait_for(pushed.wait(), 1)
        await client.async_keep_warm_start(3)
        assert client.connected
    assert requests == [(1, "36"), (1, "4A")]


async def test_keep_warm_starts_on_persistent_session_at_boundary(serve: Any) -> None:
    kettle = FakeKettle({"36": READY_60_STATUS, "4A": ACK})
    client = await _client(serve, kettle)
    async with client:
        await client.async_connect(lambda _: None, lambda _: None)
        await client.async_keep_warm_start(3)
        assert client.connected
        assert len(kettle.keep_connect) == 1
    assert kettle.requests == [("36", b""), ("4A", b"\x03")]


async def test_queued_keep_warm_checks_status_after_reconnect(serve: Any) -> None:
    kettle = FakeKettle({"36": READY_59_STATUS, "4A": ACK})
    client = await _client(serve, kettle)
    async with client:
        await client.async_connect(lambda _: None, lambda _: None)
        pending = asyncio.create_task(client.async_standby())
        await asyncio.wait_for(kettle.request_received.wait(), 1)
        keep_warm = asyncio.create_task(client.async_keep_warm_start(3))
        await asyncio.sleep(0)
        assert kettle.writer is not None
        kettle.writer.close()
        with pytest.raises(AppKettleConnectionError):
            await pending
        with pytest.raises(AppKettleCommandRejectedError, match="temperature"):
            await keep_warm
        assert len(kettle.keep_connect) == 2
    assert kettle.requests == [("42", b""), ("36", b"")]


async def test_stop_queued_behind_keep_warm_status_timeout(serve: Any) -> None:
    kettle = FakeKettle({"3A": ACK})
    client = await _client(serve, kettle, client_timeout=0.1)
    async with client:
        await client.async_connect(lambda _: None, lambda _: None)
        start = asyncio.create_task(client.async_keep_warm_start(3))
        await asyncio.wait_for(kettle.request_received.wait(), 1)
        stop = asyncio.create_task(client.async_stop())
        with pytest.raises(AppKettleTimeoutError):
            await start
        await asyncio.wait_for(stop, 1)
    assert kettle.requests == [("36", b""), ("3A", b"")]


@pytest.mark.parametrize("reply", [b"", None])
async def test_keep_warm_status_failure_does_not_send_command(
    serve: Any, reply: bytes | None
) -> None:
    kettle = FakeKettle({"4A": ACK})
    if reply is not None:
        kettle.replies["36"] = reply
    with pytest.raises((AppKettleProtocolError, AppKettleTimeoutError)):
        await (await _client(serve, kettle, client_timeout=0.1)).async_keep_warm_start(3)
    assert kettle.requests == [("36", b"")]


@pytest.mark.parametrize("duration", [-1, 0, 31, 256, True, False, 1.5, "1", None])
async def test_keep_warm_ranges_are_checked_before_connecting(duration: Any) -> None:
    client = AppKettleClient("127.0.0.1", "123", port=1, timeout=1)
    with patch("asyncio.open_connection") as connect:
        with pytest.raises(AppKettleCommandRejectedError, match="integer from 1 to 30"):
            await client.async_keep_warm_start(duration)
        connect.assert_not_called()


async def test_keep_warm_nack_has_no_wake_or_fallback(serve: Any) -> None:
    kettle = FakeKettle({"36": READY_60_STATUS, "4A": b"\x00"})
    with pytest.raises(AppKettleCommandRejectedError):
        await (await _client(serve, kettle)).async_keep_warm_start(10)
    assert kettle.requests == [("36", b""), ("4A", b"\x0a")]


@pytest.mark.parametrize(
    ("target", "keep_warm"),
    [(39, 0), (101, 0), (100, -1), (100, 31), (True, 0), (100, False), (99.5, 0)],
)
async def test_boil_ranges_are_checked_before_connecting(target: Any, keep_warm: Any) -> None:
    client = AppKettleClient("127.0.0.1", "123", port=1, timeout=1)
    with pytest.raises(AppKettleCommandRejectedError, match="integer"):
        await client.async_boil(target, keep_warm)


async def test_without_ready_frame_times_out(serve: Any) -> None:
    kettle = FakeKettle({"3A": ACK}, init=False)
    with pytest.raises(AppKettleTimeoutError):
        await (await _client(serve, kettle, client_timeout=0.1)).async_stop()
    assert kettle.requests == []


async def test_closed_connection(serve: Any) -> None:
    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.close()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler))
    with pytest.raises(AppKettleConnectionError, match="closed"):
        await client.async_stop()


async def test_unreachable() -> None:
    client = AppKettleClient("127.0.0.1", "123", port=1, timeout=1)
    with pytest.raises(AppKettleConnectionError, match="Cannot reach"):
        await client.async_stop()


def test_serial_wraps() -> None:
    client = AppKettleClient("127.0.0.1", "123")
    serials = [client.next_serial() for _ in range(256)]
    assert serials[0] == 1
    assert serials[254] == 255
    assert serials[255] == 1


async def test_check_connection_sends_nothing(serve: Any) -> None:
    received: list[bytes] = []
    done = asyncio.Event()

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        received.append(await reader.read())
        writer.close()
        done.set()

    port = await serve(handler)
    elapsed = await AppKettleClient("127.0.0.1", "123", port=port).async_check_connection()
    assert elapsed >= 0
    await asyncio.wait_for(done.wait(), 1)
    assert received == [b""]


async def test_check_connection_unreachable() -> None:
    client = AppKettleClient("127.0.0.1", "123", port=1, timeout=1)
    with pytest.raises(AppKettleConnectionError, match="Cannot reach"):
        await client.async_check_connection()


def test_empty_imei_is_rejected() -> None:
    with pytest.raises(ValueError, match="imei"):
        AppKettleClient("127.0.0.1", "")


async def test_get_info_returns_matching_reply() -> None:
    reply = DiscoveryReply("192.0.2.10", b"000000000001234#a#b#V1.2#c#d#{}")
    with patch("aioappkettle.client.async_probe_host", return_value=reply) as probe:
        info = await AppKettleClient("192.0.2.10", "000000000001234").async_get_info()
    probe.assert_awaited_once_with("192.0.2.10", 10.0)
    assert info.firmware_version == "V1.2"


async def test_get_info_without_reply() -> None:
    with (
        patch("aioappkettle.client.async_probe_host", return_value=None),
        pytest.raises(AppKettleTimeoutError),
    ):
        await AppKettleClient("192.0.2.10", "1").async_get_info()


async def test_get_info_rejects_other_kettle() -> None:
    reply = DiscoveryReply("192.0.2.10", b"000000000009999#a#b#V1#c#d#{}")
    with (
        patch("aioappkettle.client.async_probe_host", return_value=reply),
        pytest.raises(AppKettleProtocolError, match="another kettle"),
    ):
        await AppKettleClient("192.0.2.10", "000000000001234").async_get_info()


async def test_persistent_push_and_commands_share_one_connection(serve: Any) -> None:
    """FR-LIB-009, SR-004/005: interleaved status must not consume command ACKs."""
    updates = []
    errors = []
    got_push = asyncio.Event()
    commands = []

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        assert await reader.readuntil(b"&&") == b"##000bKeepConnect&&"
        writer.write(across_frame("A4", b"\x00"))
        await writer.drain()
        try:
            while True:
                request = parse_across(decode_frame(await reader.readuntil(b"&&"))["data2"])
                commands.append(request.api)
                # Real pushes use wifi_cmd, not app_cmd, and their own serial.
                writer.write(
                    encode_frame(
                        {"wifi_cmd": "62", "data3": build_across("36", 170, HEATING_STATUS)}
                    )
                )
                await writer.drain()
                if request.api != "36":
                    await got_push.wait()
                    writer.write(across_frame(request.api, ACK))
                    await writer.drain()
        except asyncio.IncompleteReadError:
            writer.close()

    def on_status(status: Any) -> None:
        updates.append(status)
        got_push.set()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler))
    async with client:
        elapsed = await client.async_connect(on_status, errors.append)
        assert await client.async_connect(on_status, errors.append) == elapsed
        assert await client.async_check_connection() == elapsed
        status = await client.async_get_status()
        assert status.state is KettleState.HEATING
        got_push.clear()
        await client.async_stop()
        assert client.connected
        assert len(updates) == 2
        assert commands == ["36", "3A"]
    assert not client.connected
    assert errors == []


async def test_boil_after_push_answered_status_keeps_session(serve: Any) -> None:
    """FR-LIB-005: boil uses the pushed status instead of forcing a reconnect.

    Regression: a connect-time API 36 answered only by a push left a possible
    late reply, so boil replaced the session; a sleeping base missed the
    replacement deadline and neither 41 nor 39 was sent.
    """
    connections = 0
    requests: list[tuple[int, str]] = []
    pushed = asyncio.Event()

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal connections
        connections += 1
        connection = connections
        await reader.readuntil(b"&&")
        writer.write(across_frame("A4", b"\x00"))
        await writer.drain()
        try:
            while True:
                request = parse_across(decode_frame(await reader.readuntil(b"&&"))["data2"])
                requests.append((connection, request.api))
                if request.api == "36":
                    writer.write(
                        encode_frame(
                            {"wifi_cmd": "62", "data3": build_across("36", 170, STANDBY_STATUS)}
                        )
                    )
                else:
                    writer.write(across_frame(request.api, ACK, serial=request.serial))
                await writer.drain()
        except asyncio.IncompleteReadError:
            writer.close()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), on_base=True)
    async with client:
        await client.async_connect(lambda _: pushed.set(), lambda _: None)
        assert (await client.async_get_status()).state is KettleState.STANDBY
        await asyncio.wait_for(pushed.wait(), 1)
        await client.async_boil(100)
    assert requests == [(1, "36"), (1, "41"), (1, "39")]


async def test_separately_delivered_off_base_push_prevents_boil(serve: Any) -> None:
    """FR-LIB-005: the single reader applies a push delivered after the reply."""
    commands: list[str] = []

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.write(across_frame("A4", b"\x00"))
        await writer.drain()
        try:
            while True:
                request = parse_across(decode_frame(await reader.readuntil(b"&&"))["data2"])
                commands.append(request.api)
                if request.api == "36":
                    writer.write(across_frame("36", READY_60_STATUS))
                    await writer.drain()
                    await asyncio.sleep(0)
                    writer.write(
                        encode_frame(
                            {
                                "wifi_cmd": "62",
                                "data3": build_across("36", 170, OFF_BASE_STATUS),
                            }
                        )
                    )
                else:
                    writer.write(across_frame(request.api, ACK))
                await writer.drain()
        except asyncio.IncompleteReadError:
            writer.close()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), timeout=2)
    async with client:
        await client.async_connect(lambda _status: None, lambda _error: None)
        with pytest.raises(AppKettleCommandRejectedError, match="base"):
            await client.async_boil(100)

    assert commands == ["36"]


async def test_standalone_ack_drains_following_status_event(serve: Any) -> None:
    """FR-LIB-004: a status buffered after an ACK is recorded before close."""
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00"),
            {"3A": [across_frame("3A", ACK) + across_frame("36", OFF_BASE_STATUS)]},
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2)
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=100)
    client.set_protocol_queue(queue)

    await client.async_stop()

    events = [queue.get_nowait() for _ in range(queue.qsize())]
    assert any(event.event == "status" and event.data["on_base"] is False for event in events)


async def test_standalone_nack_drains_following_status_event(serve: Any) -> None:
    """FR-LIB-004: a status after a rejected reply is recorded before close."""
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00"),
            {"3A": [across_frame("3A", b"\x00") + across_frame("36", OFF_BASE_STATUS)]},
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2)
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=100)
    client.set_protocol_queue(queue)

    with pytest.raises(AppKettleCommandRejectedError):
        await client.async_stop()

    events = [queue.get_nowait() for _ in range(queue.qsize())]
    assert any(event.event == "status" and event.data["on_base"] is False for event in events)


async def test_standalone_nack_survives_malformed_following_status(serve: Any) -> None:
    """FR-LIB-005: malformed buffered status cannot mask a known command rejection."""
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00"),
            {"3A": [across_frame("3A", b"\x00") + across_frame("36", b"\xc8")]},
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=2)

    with pytest.raises(AppKettleCommandRejectedError) as rejected:
        await client.async_stop()

    assert rejected.value.api == "STOP_BOIL"
    assert rejected.value.reply_content == b"\x00"
    assert isinstance(rejected.value.__cause__, AppKettleProtocolError)


async def test_persistent_off_base_and_reconnect(serve: Any) -> None:
    """FR-LIB-009: base removal stays connected; remote close is reported."""
    kettle = FakeKettle({"36": OFF_BASE_STATUS, "3A": ACK})
    client = await _client(serve, kettle)
    updates = []
    errors = []
    disconnected = asyncio.Event()

    def on_disconnect(error: Any) -> None:
        errors.append(error)
        disconnected.set()

    assert client.remote_address is None
    async with client:
        await client.async_connect(updates.append, on_disconnect)
        await client.async_get_status()
        assert client.connected
        assert client.remote_address == "127.0.0.1"
        assert updates[-1].state is KettleState.OFF_BASE
        assert updates[-1].temperature_c is None
        assert kettle.writer is not None
        kettle.writer.close()
        await asyncio.wait_for(disconnected.wait(), 1)
        assert not client.connected
        with pytest.raises(AppKettleConnectionError):
            await client.async_stop()
        await client.async_connect(updates.append, on_disconnect)
        await client.async_stop()
        assert len(kettle.keep_connect) == 2
        assert kettle.requests == [("36", b""), ("3A", b"")]
    assert len(errors) == 1


@pytest.mark.parametrize("blocked_send", [False, True])
async def test_persistent_silence_times_out(
    serve: Any, monkeypatch: pytest.MonkeyPatch, *, blocked_send: bool
) -> None:
    """FR-LIB-009/018, SR-012: probe send and reply wait share a bounded timeout."""
    kettle = FakeKettle({})
    probe_timeout = 0.1
    client = await _client(serve, kettle, client_timeout=probe_timeout)
    client.push_timeout = 0.02
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue()
    client.set_protocol_queue(queue)
    disconnected = asyncio.Event()
    errors = []

    def on_disconnect(error: Any) -> None:
        errors.append(error)
        disconnected.set()

    async with client:
        await client.async_connect(lambda _: None, on_disconnect)
        if blocked_send:
            session = client._push_session
            assert session is not None
            monkeypatch.setattr(session._writer, "drain", asyncio.Event().wait)
        await asyncio.wait_for(kettle.request_received.wait(), 1)
        client.timeout = 0.8
        await asyncio.wait_for(disconnected.wait(), 1)
        assert not client.connected
        assert not client._lock.locked()
    assert isinstance(errors[0], AppKettleTimeoutError)
    assert kettle.requests == [("36", b"")]
    probe_events = [
        event
        for event in (queue.get_nowait() for _ in range(queue.qsize()))
        if event.event.startswith("status_probe_")
    ]
    assert [event.event for event in probe_events] == (
        ["status_probe_timeout"] if blocked_send else ["status_probe_sent", "status_probe_timeout"]
    )
    assert probe_events[-1].data["timeout_s"] == probe_timeout


async def test_persistent_silence_probe_restores_status_and_command_access(serve: Any) -> None:
    """FR-LIB-009, SR-012: one read-only probe restores status before commands."""
    kettle = FakeKettle({"36": READY_60_STATUS, "3A": ACK})
    client = await _client(serve, kettle, client_timeout=0.2)
    client.push_timeout = 0.03
    updates = []
    errors = []
    status_received = asyncio.Event()

    def on_status(status: Any) -> None:
        updates.append(status)
        status_received.set()

    async with client:
        await client.async_connect(on_status, errors.append)
        await asyncio.wait_for(status_received.wait(), 1)
        assert client.connected
        assert updates[-1].state is KettleState.READY
        await client.async_stop()
        assert client.connected
        assert kettle.requests == [("36", b""), ("3A", b"")]
        assert len(kettle.keep_connect) == 1
        assert errors == []


async def test_skipped_probe_records_push_envelope_reply(serve: Any) -> None:
    """FR-LIB-018: journal why the watchdog skipped its probe after a push-envelope reply."""
    push_reply = encode_frame(
        {"wifi_cmd": "62", "imei": "123", "data3": _response_across("36", 99, STANDBY_STATUS)}
    )
    requests: list[str] = []
    port = await serve(
        _scripted_kettle(across_frame("A4", b"\x00"), {"36": [push_reply]}, requests)
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=1, on_base=True)
    client.push_timeout = 0.05
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue()
    client.set_protocol_queue(queue)
    disconnected = asyncio.Event()
    async with client:
        await client.async_connect(lambda _: None, lambda _: disconnected.set())
        await client.async_get_status()
        await asyncio.wait_for(disconnected.wait(), 1)
    events = [queue.get_nowait() for _ in range(queue.qsize())]
    frames = [event.data for event in events if event.event == "frame_received"]
    assert [(frame["api"], frame["push_envelope"]) for frame in frames] == [
        ("A4", False),
        ("36", True),
    ]
    skipped = [event.data for event in events if event.event == "status_probe_skipped"]
    assert skipped == [
        {"request_waiting": False, "unanswered_apis": "", "status_reply_pending": True}
    ]
    assert not any(event.event == "status_probe_sent" for event in events)
    assert requests == ["36"]


@pytest.mark.parametrize("late_push", [True, False])
async def test_late_status_reply_with_request_serial_restores_probe(
    serve: Any, *, late_push: bool
) -> None:
    """FR-LIB-009, FR-LIB-018: the request serial arriving later clears the late reply."""
    push_reply = encode_frame(
        {"wifi_cmd": "62", "imei": "123", "data3": _response_across("36", 99, STANDBY_STATUS)}
    )
    late_payload = {
        "wifi_cmd": "62",
        "imei": "123",
        "data3": _response_across("36", 1, STANDBY_STATUS),
    }
    if not late_push:
        late_payload["app_cmd"] = "62"
    requests: list[str] = []
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00"), {"36": [push_reply, encode_frame(late_payload)]}, requests
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=1, on_base=True)
    client.push_timeout = 0.05
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue()
    client.set_protocol_queue(queue)
    async with client:
        await client.async_connect(lambda _: None, lambda _: None)
        await client.async_get_status()
        events: list[ProtocolEvent] = []
        async with asyncio.timeout(1):
            while not events or events[-1].event != "status_probe_sent":
                events.append(await queue.get())
    late = [event.data for event in events if event.event == "late_status_reply"]
    assert len(late) == 1
    assert late[0]["age_s"] >= 0
    assert {key: value for key, value in late[0].items() if key != "age_s"} == {
        "serial": 1,
        "push_envelope": late_push,
        "status_reply_pending": False,
    }
    assert not any(event.event == "status_probe_skipped" for event in events)
    assert requests[0] == "36"


async def test_request_serial_after_late_reply_window_keeps_reply_pending(
    serve: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FR-LIB-009, FR-LIB-018: a push counter reaching the serial later does not clear it."""
    monkeypatch.setattr("aioappkettle.client._LATE_STATUS_REPLY_WINDOW", -1.0)
    push_reply = encode_frame(
        {"wifi_cmd": "62", "imei": "123", "data3": _response_across("36", 99, STANDBY_STATUS)}
    )
    counter_push = encode_frame(
        {"wifi_cmd": "62", "imei": "123", "data3": _response_across("36", 1, STANDBY_STATUS)}
    )
    requests: list[str] = []
    port = await serve(
        _scripted_kettle(across_frame("A4", b"\x00"), {"36": [push_reply, counter_push]}, requests)
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=1, on_base=True)
    client.push_timeout = 0.05
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue()
    client.set_protocol_queue(queue)
    async with client:
        await client.async_connect(lambda _: None, lambda _: None)
        await client.async_get_status()
        events: list[ProtocolEvent] = []
        async with asyncio.timeout(1):
            while not events or events[-1].event != "status_probe_skipped":
                events.append(await queue.get())
    ignored = [event.data for event in events if event.event == "late_status_reply_ignored"]
    assert [(data["serial"], data["push_envelope"]) for data in ignored] == [(1, True)]
    assert not any(event.event == "late_status_reply" for event in events)
    assert events[-1].data["status_reply_pending"] is True
    assert requests == ["36"]


@pytest.mark.parametrize("renaming", [False, True])
async def test_probe_runs_during_udp_discovery(serve: Any, *, renaming: bool) -> None:
    """FR-LIB-009: UDP discovery and name read-back do not suppress a TCP probe."""
    kettle = FakeKettle({"45": ACK, "36": READY_60_STATUS})
    client = await _client(serve, kettle, client_timeout=1)
    client.push_timeout = 0.05
    status_received = asyncio.Event()
    errors = []

    async def discover(_host: str, _timeout: float) -> DiscoveryReply:
        # Discovery holds the client lock until after the watchdog probe.
        await asyncio.wait_for(status_received.wait(), 0.5)
        return DiscoveryReply("127.0.0.1", b'123#x#y#V1#z#w#{"AP_ssid":"Test-Name"}')

    with (
        patch("aioappkettle.client.async_probe_host", side_effect=discover),
        patch("aioappkettle.client._NAME_READ_BACK_DELAY", 0),
    ):
        async with client:
            await client.async_connect(lambda _: status_received.set(), errors.append)
            operation = client.async_set_name("Test-Name") if renaming else client.async_get_info()
            info = await operation
            assert info.name == "Test-Name"
            assert client.connected
            assert not errors
    assert [api for api, _ in kettle.requests] == (["45", "36"] if renaming else ["36"])


async def test_stop_queued_during_failed_probe_uses_new_session(serve: Any) -> None:
    """FR-LIB-009, SR-003: an unsent Stop can proceed after a failed probe."""
    kettle = FakeKettle({"3A": ACK})
    client = await _client(serve, kettle, client_timeout=0.05)
    client.push_timeout = 0.06
    errors = []

    async with client:
        await client.async_connect(lambda _: None, errors.append)
        await asyncio.wait_for(kettle.request_received.wait(), 1)
        assert kettle.requests == [("36", b"")]
        # The probe already has its own deadline; leave time for Stop to reconnect.
        client.timeout = 0.3
        await client.async_stop()
        assert kettle.requests == [("36", b""), ("3A", b"")]
        assert len(kettle.keep_connect) == 2
        assert client.connected
    assert len(errors) == 1
    assert isinstance(errors[0], AppKettleTimeoutError)


@pytest.mark.parametrize("delay_handshake", [True, False])
async def test_stop_shares_timeout_with_probe_wait_and_replacement(
    serve: Any, delay_handshake: bool
) -> None:
    """NFR-PERF-002: neither a new handshake nor an ACK receives a fresh budget."""
    initial = FakeKettle({})
    replacement_started = asyncio.Event()
    stops: list[str] = []
    connections = 0

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal connections
        connections += 1
        if connections == 1:
            await initial.handler(reader, writer)
            return
        try:
            await reader.readuntil(b"&&")
            replacement_started.set()
            if delay_handshake:
                await asyncio.sleep(0.22)
            writer.write(across_frame("A4", b"\x00"))
            request = parse_across(decode_frame(await reader.readuntil(b"&&"))["data2"])
            stops.append(request.api)
            if not delay_handshake:
                await asyncio.sleep(0.22)
            if not reader.at_eof():
                writer.write(across_frame("3A", ACK))
                await reader.read()
        except asyncio.IncompleteReadError:
            pass
        finally:
            writer.close()

    errors = []
    client = AppKettleClient(
        "127.0.0.1", "123", port=await serve(handler), timeout=0.16, push_timeout=0.06
    )
    async with client:
        await client.async_connect(lambda _: None, errors.append)
        await asyncio.wait_for(initial.request_received.wait(), 1)
        client.timeout = 0.3
        client.push_timeout = 2
        with pytest.raises(AppKettleTimeoutError):
            await client.async_stop()
        assert replacement_started.is_set()
        assert client.connected is not delay_handshake
        assert stops == ([] if delay_handshake else ["3A"])
        assert initial.requests == [("36", b"")]
        assert len(errors) == 1
        assert isinstance(errors[0], AppKettleTimeoutError)
    assert connections == 2


@pytest.mark.parametrize("cancel_request", [False, True])
async def test_stop_interrupted_while_waiting_for_probe(serve: Any, cancel_request: bool) -> None:
    """FR-LIB-009 and NFR-PERF-002: distinguish caller cancellation from timeout."""
    kettle = FakeKettle({"3A": ACK})
    client = await _client(serve, kettle)
    client.push_timeout = 0.06
    status_received = asyncio.Event()
    errors = []
    async with client:
        await client.async_connect(lambda _: status_received.set(), errors.append)
        await asyncio.wait_for(kettle.request_received.wait(), 1)
        if cancel_request:
            stop = asyncio.create_task(client.async_stop())
            await asyncio.sleep(0)
            stop.cancel()
            with pytest.raises(asyncio.CancelledError):
                await stop
            assert not client.connected
            assert len(errors) == 1
            assert isinstance(errors[0], AppKettleConnectionError)
            assert kettle.requests == [("36", b"")]
            await asyncio.wait_for(kettle.closed.wait(), 1)
            return
        client.timeout = 0.05
        client.push_timeout = 2
        with pytest.raises(AppKettleTimeoutError):
            await client.async_stop()
        assert kettle.requests == [("36", b"")]
        assert client.connected
        assert not errors

        assert kettle.writer is not None
        kettle.writer.write(across_frame("36", READY_60_STATUS))
        await kettle.writer.drain()
        await asyncio.wait_for(status_received.wait(), 1)
        await client.async_stop()
        assert kettle.requests == [("36", b""), ("3A", b"")]
        assert len(kettle.keep_connect) == 1
        assert not errors


@pytest.mark.parametrize("matching_serial", [True, False])
async def test_probe_status_without_resumed_push_expires_without_another_probe(
    serve: Any, *, matching_serial: bool
) -> None:
    """FR-LIB-009/018, SR-012: status replies do not rearm the probe."""
    requests: list[str] = []

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.write(across_frame("A4", b"\x00"))
        await writer.drain()
        try:
            while True:
                request = parse_across(decode_frame(await reader.readuntil(b"&&"))["data2"])
                requests.append(request.api)
                serial = request.serial if matching_serial else (request.serial + 1) % 256
                writer.write(across_frame("36", READY_60_STATUS, serial=serial))
                await writer.drain()
        except asyncio.IncompleteReadError:
            writer.close()

    client = AppKettleClient(
        "127.0.0.1", "123", port=await serve(handler), timeout=0.2, push_timeout=0.08
    )
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=100)
    client.set_protocol_queue(queue)
    disconnected = asyncio.Event()
    status_received = asyncio.Event()

    async with client:
        await client.async_connect(lambda _: status_received.set(), lambda _: disconnected.set())
        await asyncio.wait_for(status_received.wait(), 1)
        assert (await client.async_get_status()).temperature_c == 60
        await asyncio.wait_for(disconnected.wait(), 1)

    events = [queue.get_nowait() for _ in range(queue.qsize())]
    assert requests == ["36", "36"]
    probe_events = [event for event in events if event.event.startswith("status_probe_")]
    assert [event.event for event in probe_events] == [
        "status_probe_sent",
        "status_probe_completed",
        "status_probe_grace_expired",
    ]
    assert probe_events[1].data["result"] == "reply"


@pytest.mark.parametrize("buffered_after_ack", [False, True])
@pytest.mark.parametrize("push_probe_reply", [False, True])
async def test_status_push_rearms_probe(
    serve: Any, *, buffered_after_ack: bool, push_probe_reply: bool
) -> None:
    """FR-LIB-009/018: a matching pushed reply permits one bounded silence probe."""
    requests: list[str] = []
    status_received = asyncio.Event()
    disconnected = asyncio.Event()

    def push(serial: int) -> bytes:
        data3 = build_across("36", serial, READY_60_STATUS)
        return encode_frame({"wifi_cmd": "62", "data3": data3})

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.write(b"##000bKeepConnect&&" + across_frame("A4", b"\x00"))
        await writer.drain()
        try:
            while True:
                request = parse_across(decode_frame(await reader.readuntil(b"&&"))["data2"])
                requests.append(request.api)
                if request.api == "36":
                    initial_push_reply = len(requests) == 1 and not buffered_after_ack
                    probe_push_reply = (
                        len(requests) == (3 if buffered_after_ack else 2) and push_probe_reply
                    )
                    if initial_push_reply or probe_push_reply:
                        writer.write(push(request.serial))
                    else:
                        writer.write(across_frame("36", READY_59_STATUS, serial=request.serial))
                elif request.api == "3A":
                    writer.write(across_frame("3A", ACK) + push(99))
                await writer.drain()
        except asyncio.IncompleteReadError:
            writer.close()

    client = AppKettleClient(
        "127.0.0.1", "123", port=await serve(handler), timeout=0.2, push_timeout=0.08
    )
    queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue()
    client.set_protocol_queue(queue)
    updates = []

    def on_status(status: Any) -> None:
        updates.append(status.temperature_c)
        status_received.set()

    async with client:
        await client.async_connect(on_status, lambda _: disconnected.set())
        await client.async_get_status()
        await asyncio.wait_for(status_received.wait(), 1)
        if buffered_after_ack:
            await client.async_stop()
            assert updates == [59, 60]
        await asyncio.wait_for(disconnected.wait(), 1)

    assert requests == (["36", "3A", "36"] if buffered_after_ack else ["36", "36"])
    probe_events = [
        event
        for event in (queue.get_nowait() for _ in range(queue.qsize()))
        if event.event.startswith("status_probe_")
    ]
    assert [event.event for event in probe_events] == [
        "status_probe_sent",
        "status_probe_completed",
        "status_probe_grace_expired",
    ]
    assert probe_events[1].data["result"] == ("push_resumed" if push_probe_reply else "reply")
    probe_temperature = 60 if push_probe_reply else 59
    assert updates == (
        [59, 60, probe_temperature] if buffered_after_ack else [60, probe_temperature]
    )


async def test_standby_after_push_silence_keeps_base_position(serve: Any) -> None:
    """FR-LIB-004, FR-LIB-005: standby after silence keeps the seated position."""
    kettle = FakeKettle({"36": READY_60_STATUS})
    client = await _client(serve, kettle)
    client.push_timeout = 0.06
    recovered = asyncio.Event()
    updates = []

    def on_status(status: Any) -> None:
        updates.append(status)
        if status.state is KettleState.STANDBY:
            recovered.set()

    async with client:
        await client.async_connect(on_status, lambda _: None)
        assert (await client.async_get_status()).on_base is True
        kettle.replies["36"] = STANDBY_STATUS
        await asyncio.wait_for(recovered.wait(), 1)
        assert updates[-1].on_base is True
        assert updates[-1].temperature_c == 20
        assert updates[-1].water_level_raw == 0
    assert kettle.requests == [("36", b"")] * 2


@pytest.mark.parametrize("scenario", ["probe", "timeout", "explicit_push"])
async def test_late_status_reply_is_discarded_before_next_exchange(
    serve: Any, scenario: str
) -> None:
    """FR-LIB-005, FR-LIB-009: a late ready reply cannot undo an off-base push."""
    connections = 0
    requests: list[tuple[int, str]] = []
    off_base = asyncio.Event()
    updates = []
    errors = []
    push = encode_frame({"wifi_cmd": "62", "data3": build_across("36", 99, OFF_BASE_STATUS)})

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal connections
        connections += 1
        connection = connections
        try:
            await reader.readuntil(b"&&")
            writer.write(across_frame("A4", b"\x00"))
            while True:
                request = parse_across(decode_frame(await reader.readuntil(b"&&"))["data2"])
                requests.append((connection, request.api))
                if request.api == "36" and connection == 1:
                    if scenario != "timeout":
                        writer.write(
                            push + across_frame("36", READY_60_STATUS, serial=request.serial)
                        )
                elif request.api == "36":
                    writer.write(across_frame("36", OFF_BASE_STATUS))
                else:
                    if scenario == "timeout":
                        writer.write(push + across_frame("36", READY_60_STATUS))
                    writer.write(across_frame(request.api, ACK))
                await writer.drain()
        except asyncio.IncompleteReadError:
            writer.close()

    def on_status(status: Any) -> None:
        updates.append(status.on_base)
        if status.on_base is False:
            off_base.set()

    client = AppKettleClient(
        "127.0.0.1",
        "123",
        port=await serve(handler),
        timeout=0.1,
        push_timeout=0.1 if scenario == "probe" else 0.5,
    )
    async with client:
        await client.async_connect(on_status, errors.append)
        if scenario == "timeout":
            with pytest.raises(AppKettleTimeoutError):
                await client.async_get_status()
        elif scenario == "explicit_push":
            assert (await client.async_get_status()).on_base is False
        else:
            await asyncio.wait_for(off_base.wait(), 1)
        await client.async_stop()
        assert updates == [False]
        with pytest.raises(AppKettleCommandRejectedError, match="base"):
            await client.async_boil(80)
        assert not errors
    # Boil is refused from the pushed off-base status without a new connection.
    assert requests == [(1, "36"), (1, "3A")]


async def test_failed_status_session_replacement_notifies_owner(serve: Any) -> None:
    """FR-LIB-009: notify once when a silent replacement fails its handshake."""
    connections = 0
    push = encode_frame({"wifi_cmd": "62", "data3": build_across("36", 99, OFF_BASE_STATUS)})
    first_session = _scripted_kettle(across_frame("A4", b"\x00"), {"36": [push]})

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal connections
        connections += 1
        if connections == 1:
            await first_session(reader, writer)
        else:
            await reader.readuntil(b"&&")
            writer.close()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), timeout=1)
    errors = []
    async with client:
        await client.async_connect(lambda _: None, errors.append)
        assert (await client.async_get_status()).on_base is False
        assert not errors
        with pytest.raises(AppKettleConnectionError) as failure:
            await client.async_get_status()
        assert errors == [failure.value]
        assert not client.connected
    assert connections == 2


@pytest.mark.parametrize(
    ("persistent", "command", "conflict_api"),
    [(False, "boil", "36"), (True, "boil", "36"), (True, "boil", "41"), (True, "warm", "36")],
)
async def test_conflicting_quarantined_status_blocks_heating(
    serve: Any, persistent: bool, command: str, conflict_api: str
) -> None:
    """FR-LIB-005: a discarded off-base observation must not authorize heat."""
    requests: list[str] = []
    ready = encode_frame(
        {"imei": "123", "wifi_cmd": "62", "data3": build_across("36", 99, READY_60_STATUS)}
    )
    replies = {"36": [ready], "41": [across_frame("41", ACK)], "3A": [across_frame("3A", ACK)]}
    replies[conflict_api].append(across_frame("36", OFF_BASE_STATUS))
    port = await serve(_scripted_kettle(across_frame("A4", b"\x00"), replies, requests))
    updates = []
    errors = []
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=1)
    async with client:
        if persistent:
            await client.async_connect(updates.append, errors.append)
        operation = client.async_boil(80) if command == "boil" else client.async_keep_warm_start(5)
        with pytest.raises(AppKettleCommandRejectedError, match="Conflicting kettle status"):
            await operation
        await client.async_stop()
    assert requests == (["36", "41", "3A"] if conflict_api == "41" else ["36", "3A"])
    assert [status.on_base for status in updates] == ([True] if persistent else [])
    assert not errors


async def test_matching_quarantined_status_does_not_block_heating(serve: Any) -> None:
    """FR-LIB-005: a reply that agrees with the push does not veto heat."""
    requests: list[str] = []
    ready = encode_frame({"wifi_cmd": "62", "data3": build_across("36", 99, READY_60_STATUS)})
    port = await serve(
        _scripted_kettle(
            across_frame("A4", b"\x00"),
            {
                "36": [ready, across_frame("36", READY_60_STATUS)],
                "41": [across_frame("41", ACK)],
                "39": [across_frame("39", ACK)],
            },
            requests,
        )
    )
    client = AppKettleClient("127.0.0.1", "123", port=port, timeout=1)
    async with client:
        await client.async_connect(lambda _: None, lambda _: None)
        await client.async_boil(80)
    assert requests == ["36", "41", "39"]


async def test_cancelled_status_waiter_quarantines_before_exchange_cleanup(serve: Any) -> None:
    """FR-LIB-009: dispatch can run between waiter cancellation and its cleanup."""
    request_sent = asyncio.Event()

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.write(across_frame("A4", b"\x00"))
        await reader.readuntil(b"&&")
        request_sent.set()
        await reader.read()
        writer.close()

    updates = []
    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), timeout=1)
    async with client:
        await client.async_connect(updates.append, lambda _: None)
        session = client._push_session
        assert session is not None
        pending = asyncio.create_task(client.async_get_status())
        await asyncio.wait_for(request_sent.wait(), 1)
        assert session._waiter is not None
        # Schedule the reader first, then cancel its waiter before either task runs.
        session._reader.feed_data(across_frame("36", READY_60_STATUS))
        session._waiter.future.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        assert updates == []


@pytest.mark.parametrize("by_timeout", [False, True])
async def test_cancelled_status_send_quarantines_reply_before_cleanup(
    serve: Any, monkeypatch: pytest.MonkeyPatch, by_timeout: bool
) -> None:
    """FR-LIB-004/009: cancellation during drain leaves the reply future pending."""
    kettle = FakeKettle({})
    client = await _client(serve, kettle, client_timeout=0.1 if by_timeout else 2)
    drain_started = asyncio.Event()
    off_base = asyncio.Event()
    updates = []

    def on_status(status: Any) -> None:
        updates.append(status.on_base)
        if status.on_base is False:
            off_base.set()

    async def blocked_drain() -> None:
        drain_started.set()
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            if by_timeout:
                # Let the reader run before the timeout unwinds the exchange.
                session._reader.feed_data(across_frame("36", READY_60_STATUS))
                await asyncio.sleep(0)
            raise

    async with client:
        await client.async_connect(on_status, lambda _: None)
        session = client._push_session
        assert session is not None
        session._reader.feed_data(across_frame("36", OFF_BASE_STATUS))
        await asyncio.wait_for(off_base.wait(), 1)
        monkeypatch.setattr(session._writer, "drain", blocked_drain)
        pending = asyncio.create_task(client.async_get_status())
        await asyncio.wait_for(drain_started.wait(), 1)
        waiter = session._waiter
        assert waiter is not None
        if not by_timeout:
            # Wake the reader before cancelling the sender; cleanup has not run yet.
            session._reader.feed_data(across_frame("36", READY_60_STATUS))
            pending.cancel()
            assert not waiter.future.done()
        expected = AppKettleTimeoutError if by_timeout else asyncio.CancelledError
        with pytest.raises(expected):
            await pending
        assert updates == [False]
        assert client.connected is by_timeout


@pytest.mark.parametrize("cancel_replacement", [False, True])
async def test_status_request_during_replacement(serve: Any, cancel_replacement: bool) -> None:
    """FR-LIB-009: notify on cancelled replacement; prepare queued reads after success."""
    handshake = asyncio.Event()
    release = asyncio.Event()
    connections = 0
    requests: list[str] = []
    push = encode_frame({"wifi_cmd": "62", "data3": build_across("36", 99, OFF_BASE_STATUS)})
    first_reads = _scripted_kettle(across_frame("A4", b"\x00"), {"36": [push]}, requests)
    fresh_read = _scripted_kettle(
        across_frame("A4", b"\x00"), {"36": [across_frame("36", READY_60_STATUS)]}, requests
    )

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal connections
        connections += 1
        connection = connections
        if connection == 2:
            handshake.set()
            await release.wait()
            if cancel_replacement:
                writer.close()
                return
        if connection < 3:
            await first_reads(reader, writer)
        else:
            await fresh_read(reader, writer)

    errors = []
    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), timeout=1)
    async with client:
        await client.async_connect(lambda _: None, errors.append)
        assert (await client.async_get_status()).on_base is False
        replacing = asyncio.create_task(client.async_get_status())
        await asyncio.wait_for(handshake.wait(), 1)
        assert not client.connected
        if cancel_replacement:
            replacing.cancel()
            with pytest.raises(asyncio.CancelledError):
                await replacing
            release.set()
            assert not client.connected
            assert len(errors) == 1
            assert isinstance(errors[0], AppKettleConnectionError)
            assert requests == ["36"]
        else:
            queued = asyncio.create_task(client.async_get_status())
            await asyncio.sleep(0)
            release.set()
            assert (await replacing).on_base is False
            assert (await queued).on_base is True
            assert connections == 3
            assert requests == ["36"] * 3
            assert not errors


async def test_persistent_command_timeout_keeps_session(serve: Any) -> None:
    """FR-LIB-009, SR-004: a timeout keeps a live session; a resend uses a new one."""
    kettle = FakeKettle({})
    client = await _client(serve, kettle, client_timeout=0.05)
    errors = []
    async with client:
        await client.async_connect(lambda _: None, errors.append)
        with pytest.raises(AppKettleTimeoutError):
            await client.async_stop()
        assert client.connected
        assert errors == []
        kettle.replies["3A"] = ACK
        await client.async_stop()
        assert client.connected
        assert kettle.requests == [("3A", b""), ("3A", b"")]
        assert len(kettle.keep_connect) == 2
    assert len(errors) == 1


@pytest.mark.parametrize("queued_during_replacement", [True, False])
async def test_stop_after_replacement_loses_session(
    serve: Any, queued_during_replacement: bool
) -> None:
    """FR-LIB-005/009: only a waiting, unsent Stop can recover the session."""
    handshake = asyncio.Event()
    release_handshake = asyncio.Event()
    connections = 0
    requests: list[str] = []
    ready = across_frame("A4", b"\x00")
    push = encode_frame({"wifi_cmd": "62", "data3": build_across("36", 99, OFF_BASE_STATUS)})
    initial = _scripted_kettle(ready, {"36": [push]}, requests)
    recovered = _scripted_kettle(ready, {"3A": [across_frame("3A", ACK)]}, requests)

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal connections
        connections += 1
        if connections == 2:
            try:
                await reader.readuntil(b"&&")
                handshake.set()
                await release_handshake.wait()
                writer.write(ready)
                request = parse_across(decode_frame(await reader.readuntil(b"&&"))["data2"])
                requests.append(request.api)
            finally:
                writer.close()
        else:
            await (initial if connections == 1 else recovered)(reader, writer)

    errors = []
    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), timeout=1)
    async with client:
        await client.async_connect(lambda _: None, errors.append)
        assert (await client.async_get_status()).on_base is False
        replacing = asyncio.create_task(client.async_get_status())
        await asyncio.wait_for(handshake.wait(), 1)
        assert not client.connected
        stop = asyncio.create_task(client.async_stop()) if queued_during_replacement else None
        if stop is not None:
            await asyncio.sleep(0)
        release_handshake.set()
        with pytest.raises(AppKettleConnectionError, match="closed the connection") as failure:
            await replacing
        if stop is not None:
            await stop
        else:
            with pytest.raises(AppKettleConnectionError):
                await client.async_stop()
        assert client.connected is queued_during_replacement
        assert errors == [failure.value]
    assert connections == (3 if queued_during_replacement else 2)
    assert requests == (["36", "36", "3A"] if queued_during_replacement else ["36", "36"])


async def test_stop_reply_is_not_drained_after_timed_out_status(
    serve: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FR-LIB-009: a timed-out waiter cannot consume a later command's reply."""
    stop_reply_sent = asyncio.Event()
    gate_started = asyncio.Event()
    release_gate = asyncio.Event()

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.write(across_frame("A4", b"\x00"))
        await writer.drain()
        try:
            while True:
                request = parse_across(decode_frame(await reader.readuntil(b"&&"))["data2"])
                if request.api == "36":
                    writer.write(across_frame("36", READY_60_STATUS))
                elif request.api == "3A":
                    writer.write(across_frame("3A", ACK))
                    await writer.drain()
                    stop_reply_sent.set()
                    continue
                await writer.drain()
        except asyncio.IncompleteReadError:
            writer.close()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), timeout=0.2)
    async with client:
        await client.async_connect(lambda _: None, lambda _: None)
        session = client._push_session
        assert session is not None
        original_sleep = asyncio.sleep

        async def hold_listener(delay: float, result: Any = None) -> Any:
            if asyncio.current_task() is session._task and delay == 0 and not gate_started.is_set():
                gate_started.set()
                await release_gate.wait()
                return result
            return await original_sleep(delay, result)

        monkeypatch.setattr("aioappkettle.client.asyncio.sleep", hold_listener)
        status_request = asyncio.create_task(client.async_get_status())
        await asyncio.wait_for(gate_started.wait(), 1)
        with pytest.raises(AppKettleTimeoutError):
            await status_request

        stop = asyncio.create_task(client.async_stop())
        await asyncio.wait_for(stop_reply_sent.wait(), 1)
        for _ in range(10):
            if session._reader._buffer:
                break
            await original_sleep(0)
        assert session._reader._buffer
        release_gate.set()
        await asyncio.wait_for(stop, 1)
        assert client.connected


async def test_external_failure_cancels_listener_before_buffered_status(serve: Any) -> None:
    """FR-LIB-009: status buffered before failure cannot restore a cleared position."""
    updates = []
    errors = []
    client = AppKettleClient("127.0.0.1", "123", port=await serve(FakeKettle({}).handler))
    async with client:
        await client.async_connect(updates.append, errors.append)
        session = client._push_session
        assert session is not None
        session._reader.feed_data(
            encode_frame(
                {
                    "wifi_cmd": "62",
                    "data3": build_across("36", 170, OFF_BASE_STATUS),
                }
            )
        )

        session.fail(AppKettleConnectionError("request failed"))
        await asyncio.sleep(0)

        assert len(errors) == 1
        assert str(errors[0]) == "request failed"
        assert updates == []


async def test_queued_stop_after_unanswered_command_uses_same_session(
    serve: Any, caplog: pytest.LogCaptureFixture
) -> None:
    """SR-003, SR-004: a stop queued behind an unanswered command is sent at once.

    A prior live test with a now-removed command exposed this failure.
    """
    kettle = FakeKettle({"36": READY_60_STATUS, "3A": ACK})
    client = await _client(serve, kettle, client_timeout=0.2)
    errors = []
    caplog.set_level(logging.DEBUG, logger="aioappkettle")
    async with client:
        await client.async_connect(lambda _: None, errors.append)
        unanswered = asyncio.create_task(client.async_keep_warm_start(10))
        await asyncio.wait_for(kettle.keep_warm_received.wait(), 1)
        stop = asyncio.create_task(client.async_stop())
        await asyncio.sleep(0)
        with pytest.raises(AppKettleTimeoutError):
            await unanswered
        await asyncio.wait_for(stop, 1)
        assert client.connected
        assert kettle.requests == [("36", b""), ("4A", b"\x0a"), ("3A", b"")]
        assert len(kettle.keep_connect) == 1
    assert errors == []
    assert "Sending API 4A" in caplog.text
    assert "Received API 3A" in caplog.text


async def test_queued_stop_reconnects_when_session_closed(serve: Any) -> None:
    """SR-003, SR-004: a queued, unsent stop is sent once after the session closed."""
    kettle = FakeKettle({"36": READY_60_STATUS, "3A": ACK})
    client = await _client(serve, kettle)
    errors = []
    async with client:
        await client.async_connect(lambda _: None, errors.append)
        unanswered = asyncio.create_task(client.async_keep_warm_start(10))
        await asyncio.wait_for(kettle.keep_warm_received.wait(), 1)
        stop = asyncio.create_task(client.async_stop())
        await asyncio.sleep(0)
        assert kettle.writer is not None
        kettle.writer.close()
        with pytest.raises(AppKettleConnectionError):
            await unanswered
        await asyncio.wait_for(stop, 1)
        assert client.connected
        assert kettle.requests == [("36", b""), ("4A", b"\x0a"), ("3A", b"")]
        assert len(kettle.keep_connect) == 2
    assert len(errors) == 1


async def test_late_reply_to_unanswered_command_is_discarded(
    serve: Any, caplog: pytest.LogCaptureFixture
) -> None:
    """FR-LIB-009, SR-004: a late ACK never confirms a later command."""
    kettle = FakeKettle({"36": READY_60_STATUS})
    client = await _client(serve, kettle, client_timeout=0.05)
    caplog.set_level(logging.DEBUG, logger="aioappkettle")
    async with client:
        await client.async_connect(lambda _: None, lambda _: None)
        with pytest.raises(AppKettleTimeoutError):
            await client.async_keep_warm_start(10)
        assert kettle.writer is not None
        kettle.writer.write(across_frame("4A", ACK))
        await kettle.writer.drain()
        for _ in range(100):
            if "Discarding late reply to API 4A" in caplog.text:
                break
            await asyncio.sleep(0.01)
        assert "Discarding late reply to API 4A" in caplog.text
        with pytest.raises(AppKettleTimeoutError):
            await client.async_keep_warm_start(10)
        assert client.connected
        # The second start checks the newest pushed status, so no API 36 is resent.
        assert kettle.requests == [("36", b""), ("4A", b"\x0a"), ("4A", b"\x0a")]
        assert len(kettle.keep_connect) == 1


async def test_persistent_nack_preserves_connection(serve: Any) -> None:
    kettle = FakeKettle({"3A": b"\x00"})
    client = await _client(serve, kettle)
    async with client:
        await client.async_connect(lambda _: None, lambda _: None)
        with pytest.raises(AppKettleCommandRejectedError):
            await client.async_stop()
        assert client.connected
    assert kettle.requests == [("3A", b"")]


async def test_persistent_nack_survives_malformed_buffered_status(serve: Any) -> None:
    """FR-LIB-005, FR-LIB-009: retain the NACK while invalidating a malformed session."""
    errors = []

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.write(across_frame("A4", b"\x00"))
        await writer.drain()
        try:
            await reader.readuntil(b"&&")
            writer.write(across_frame("3A", b"\x00") + across_frame("36", b"\xc8"))
            await writer.drain()
            await reader.read()
        finally:
            writer.close()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), timeout=1)
    async with client:
        await client.async_connect(lambda _: None, errors.append)
        with pytest.raises(AppKettleCommandRejectedError) as rejected:
            await client.async_stop()

        assert rejected.value.api == "STOP_BOIL"
        assert rejected.value.reply_content == b"\x00"
        assert not client.connected
        assert len(errors) == 1
        assert isinstance(errors[0], AppKettleProtocolError)


async def test_persistent_handshake_timeout_releases_socket(serve: Any) -> None:
    kettle = FakeKettle({}, init=False)
    client = await _client(serve, kettle, client_timeout=0.02)
    client.handshake_timeout = 0.02
    with pytest.raises(AppKettleTimeoutError):
        await client.async_connect(lambda _: None, lambda _: None)
    await asyncio.wait_for(kettle.closed.wait(), 1)
    assert not client.connected


async def test_persistent_unreachable() -> None:
    client = AppKettleClient("127.0.0.1", "123", port=1)
    with pytest.raises(AppKettleConnectionError):
        await client.async_connect(lambda _: None, lambda _: None)
    assert not client.connected


async def test_cancelled_persistent_command_invalidates_session(serve: Any) -> None:
    """FR-LIB-009, SR-004: cancellation must not leave a late ACK for another command."""
    kettle = FakeKettle({})
    client = await _client(serve, kettle)
    errors = []
    async with client:
        await client.async_connect(lambda _: None, errors.append)
        command = asyncio.create_task(client.async_stop())
        await asyncio.wait_for(kettle.request_received.wait(), 1)
        command.cancel()
        with pytest.raises(asyncio.CancelledError):
            await command
        assert not client.connected
        await client.async_connect(lambda _: None, errors.append)
        assert kettle.requests == [("3A", b"")]
    assert len(errors) == 1


async def test_cancelled_handshake_releases_socket(serve: Any) -> None:
    kettle = FakeKettle({}, init=False)
    client = await _client(serve, kettle)
    connection = asyncio.create_task(client.async_connect(lambda _: None, lambda _: None))
    await asyncio.wait_for(kettle.handshake_received.wait(), 1)
    connection.cancel()
    with pytest.raises(asyncio.CancelledError):
        await connection
    await asyncio.wait_for(kettle.closed.wait(), 1)
    assert not client.connected


@pytest.mark.parametrize("data", [across_frame("36", b"\xc8"), b"x" * 66560])
async def test_bad_pushed_status_disconnects(serve: Any, data: bytes) -> None:
    """FR-LIB-009: malformed status or unbounded partial framing is a session failure."""
    kettle = FakeKettle({})
    client = await _client(serve, kettle)
    errors = []
    disconnected = asyncio.Event()

    def on_disconnect(error: Any) -> None:
        errors.append(error)
        disconnected.set()

    async with client:
        await client.async_connect(lambda _: None, on_disconnect)
        assert kettle.writer is not None
        kettle.writer.write(data)
        with suppress(ConnectionResetError):
            await kettle.writer.drain()
        await asyncio.wait_for(disconnected.wait(), 1)
        assert not client.connected
    assert isinstance(errors[0], AppKettleProtocolError)


async def test_read_imei_sends_only_keep_connect(serve: Any) -> None:
    """FR-LIB-011, SR-002: the IMEI comes from the kettle's own answer over TCP."""
    kettle = FakeKettle({})
    client = await _client(serve, kettle)
    client.imei = "configured"
    assert await client.async_read_imei() == "123"
    await asyncio.wait_for(kettle.closed.wait(), 1)
    assert kettle.keep_connect == [b"##000bKeepConnect&&"]
    assert kettle.requests == []


async def test_read_imei_without_identity(serve: Any) -> None:
    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.write(across_frame("A4", b"\x00", imei=None))
        await writer.drain()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), timeout=1)
    with pytest.raises(AppKettleIdentityError) as err:
        await client.async_read_imei()
    assert err.value.reported is None


async def test_read_imei_unreachable() -> None:
    client = AppKettleClient("127.0.0.1", "123", port=1, timeout=1)
    with pytest.raises(AppKettleConnectionError):
        await client.async_read_imei()


async def test_read_imei_reuses_persistent_session(serve: Any) -> None:
    """SR-005: no competing socket while the session is alive."""
    kettle = FakeKettle({"36": HEATING_STATUS})
    async with await _client(serve, kettle) as client:
        await client.async_connect(lambda _status: None, lambda _err: None)
        assert await client.async_read_imei() == "123"
        assert len(kettle.keep_connect) == 1


@pytest.mark.parametrize("reported", ["GD0-00000-abcd", None])
async def test_other_kettle_is_never_controlled(serve: Any, reported: str | None) -> None:
    """SR-013: a device that is not the configured kettle receives no request."""

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.write(across_frame("A4", b"\x00", imei=reported))
        await writer.drain()
        with suppress(asyncio.IncompleteReadError):
            requests.append(await reader.readuntil(b"&&"))

    requests: list[bytes] = []
    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), timeout=1)
    with pytest.raises(AppKettleIdentityError) as err:
        await client.async_stop()
    assert err.value.reported == reported
    with pytest.raises(AppKettleIdentityError):
        await client.async_connect(lambda _status: None, lambda _err: None)
    assert not client.connected
    await asyncio.sleep(0)
    assert requests == []


async def test_push_from_other_kettle_disconnects(serve: Any) -> None:
    """SR-013: a later frame with another IMEI ends the session."""
    errors: list[Any] = []
    disconnected = asyncio.Event()

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"&&")
        writer.write(across_frame("A4", b"\x00"))
        writer.write(across_frame("36", HEATING_STATUS, imei="GD0-00000-abcd"))
        await writer.drain()
        with suppress(asyncio.IncompleteReadError):
            await reader.readuntil(b"&&")

    def on_disconnect(error: Any) -> None:
        errors.append(error)
        disconnected.set()

    client = AppKettleClient("127.0.0.1", "123", port=await serve(handler), timeout=1)
    async with client:
        await client.async_connect(lambda _status: None, on_disconnect)
        await asyncio.wait_for(disconnected.wait(), 1)
        assert not client.connected
    assert isinstance(errors[0], AppKettleIdentityError)
