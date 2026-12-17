# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""UDP discovery tests (FR-LIB-003, FR-LIB-006, FR-LIB-010, FR-LIB-019, SR-012)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime
import json
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from aioappkettle import (
    AppKettleProtocolError,
    DiscoveryReply,
    async_discover,
    async_probe_host,
    build_probe,
    parse_discovery_reply,
)
from aioappkettle.discovery import _DiscoveryProtocol, _HostProbeProtocol


@pytest.fixture
async def literal_resolver() -> AsyncIterator[None]:
    """Resolve IP literals without the socket module, which pytest-socket blocks (SR-009)."""

    async def resolve(host: str, port: int, **_kwargs: Any) -> list[tuple[Any, ...]]:
        return [(2, 2, 17, "", (host, port))]

    loop = asyncio.get_running_loop()
    with patch.object(loop, "getaddrinfo", side_effect=resolve):
        yield


def test_build_probe() -> None:
    assert build_probe(datetime(2026, 12, 10, 23, 5, 9)) == b"Probe#2026-12-10-23-05-09-1"  # noqa: DTZ001


def test_protocol_collects_replies() -> None:
    protocol = _DiscoveryProtocol()
    protocol.datagram_received(b"Probe#loopback", ("192.0.2.1", 15103))
    protocol.datagram_received(b"reply", ("192.0.2.10", 15103))
    assert len(protocol.replies) == 1
    assert protocol.replies[0].host == "192.0.2.10"
    assert protocol.replies[0].payload == b"reply"


async def test_async_discover_sends_probe_and_closes() -> None:
    transport = MagicMock()
    protocol = _DiscoveryProtocol()
    protocol.datagram_received(b"reply", ("192.0.2.10", 15103))
    loop = asyncio.get_running_loop()
    with patch.object(
        loop, "create_datagram_endpoint", return_value=(transport, protocol)
    ) as endpoint:
        replies = await async_discover(listen_time=0, broadcast_address="192.0.2.255")
    assert endpoint.call_args.kwargs["allow_broadcast"] is True
    assert endpoint.call_args.kwargs["local_addr"] == ("0.0.0.0", 15103)
    transport.sendto.assert_called_once()
    data, target = transport.sendto.call_args.args
    assert data.startswith(b"Probe#")
    assert target == ("192.0.2.255", 15103)
    transport.close.assert_called_once()
    assert [reply.host for reply in replies] == ["192.0.2.10"]


async def test_async_discover_skips_when_port_busy() -> None:
    loop = asyncio.get_running_loop()
    with patch.object(loop, "create_datagram_endpoint", side_effect=OSError("in use")):
        assert await async_discover(listen_time=0) == []


IMEI = "GD0-00000-abcd"
DETAILS = '{"AP_ssid":"AK_Example","devRouter":"example-net","deviceStatus":"aa#bb"}'


def _reply(payload: str, host: str = "192.0.2.10") -> DiscoveryReply:
    return DiscoveryReply(host, payload.encode())


def test_parse_reply_reference_layout() -> None:
    """Observed layout (FR-LIB-006); ``devRouter`` is the network, JSON may contain '#'."""
    info = parse_discovery_reply(_reply(f"{IMEI}#123456##0.4.9#&&1#0000#{DETAILS}"))
    assert info.imei == IMEI
    assert info.host == "192.0.2.10"
    assert info.firmware_version == "0.4.9"
    assert info.wifi_ssid == "example-net"
    assert info.details["AP_ssid"] == "AK_Example"
    assert info.name == "AK_Example"
    assert info.details["deviceStatus"] == "aa#bb"
    assert info.on_base is None
    assert info.water_level_raw is None


@pytest.mark.parametrize(
    ("device_status", "on_base", "level"),
    [
        # Observed with 1000 ml on the base, then lifted off.
        ("00030000206403440000", True, 836),
        ("00000000106400000000", False, None),
        ("0003", None, None),
        ("000300002064034400zz", None, None),
    ],
)
def test_parse_reply_device_status(
    device_status: str, on_base: bool | None, level: int | None
) -> None:
    """Raw water level and on-base flag follow the observed layout (FR-LIB-006)."""
    details = f'{{"deviceStatus":"{device_status}"}}'
    info = parse_discovery_reply(_reply(f"{IMEI}#x#y#V1#z#w#{details}"))
    assert info.on_base is on_base
    assert info.water_level_raw == level


def test_parse_reply_unknown_fields_stay_unknown() -> None:
    info = parse_discovery_reply(_reply(f"{IMEI}#x#y# #z#w#"))
    assert info.firmware_version is None
    assert info.wifi_ssid is None
    assert info.details == {}
    info = parse_discovery_reply(_reply(f'{IMEI}#x#y#V1#z#w#{{"devRouter": 5}}'))
    assert info.wifi_ssid is None


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (b"\xff\xfe", "not UTF-8"),
        (b"Probe#2026-12-10-23-05-09-1", "probe"),
        (b"1#2#3", "too few"),
        (b"#1#2#3#4#5#{}", "IMEI"),
        (b"GD0 1#1#2#3#4#5#{}", "IMEI"),
        (b"1#1#2#3#4#5#{", "not JSON"),
        (b"1#1#2#3#4#5#[]", "JSON object"),
    ],
)
def test_parse_reply_rejects_malformed(payload: bytes, message: str) -> None:
    with pytest.raises(AppKettleProtocolError, match=message):
        parse_discovery_reply(DiscoveryReply("192.0.2.10", payload))


@pytest.mark.parametrize("name", ["Küche", "Кухня", "A" * 33, " AK_Test "])  # cspell:ignore Кухня
def test_parse_literal_kettle_name(name: str) -> None:
    """FR-LIB-019: UTF-8 names remain literal, including existing oversized names."""
    details = json.dumps({"AP_ssid": name}, ensure_ascii=False)
    info = parse_discovery_reply(_reply(f"{IMEI}#x#y#V1#z#w#{details}"))
    assert info.name == name
    assert info.details["AP_ssid"] == name


@pytest.mark.parametrize("name", [None, "", "  ", 5])
def test_missing_kettle_name_is_unknown(name: object) -> None:
    """FR-LIB-019: never invent an AP prefix or a fallback name."""
    details = json.dumps({"AP_ssid": name})
    info = parse_discovery_reply(_reply(f"{IMEI}#x#y#V1#z#w#{details}"))
    assert info.name is None


async def test_probe_protocol_filters_datagrams() -> None:
    protocol = _HostProbeProtocol(frozenset({"192.0.2.10"}))
    protocol.datagram_received(b"other", ("192.0.2.11", 15103))
    protocol.datagram_received(b"Probe#loopback", ("192.0.2.10", 15103))
    assert not protocol.reply.done()
    protocol.datagram_received(b"first", ("192.0.2.10", 15103))
    protocol.datagram_received(b"second", ("192.0.2.10", 15103))
    assert (await protocol.reply).payload == b"first"


@pytest.mark.usefixtures("literal_resolver")
async def test_probe_host_unicast_from_discovery_port() -> None:
    transport = MagicMock()
    loop = asyncio.get_running_loop()

    async def endpoint(factory: Any, **kwargs: Any) -> tuple[MagicMock, Any]:
        protocol = factory()
        protocol.datagram_received(b"reply", ("192.0.2.10", 15103))
        return transport, protocol

    with patch.object(loop, "create_datagram_endpoint", side_effect=endpoint) as create:
        reply = await async_probe_host("192.0.2.10", listen_time=1)
    assert create.call_args.kwargs["local_addr"] == ("0.0.0.0", 15103)
    assert "allow_broadcast" not in create.call_args.kwargs
    transport.sendto.assert_called_once()
    data, target = transport.sendto.call_args.args
    assert data.startswith(b"Probe#")
    assert target == ("192.0.2.10", 15103)
    transport.close.assert_called_once()
    assert reply == DiscoveryReply("192.0.2.10", b"reply")


@pytest.mark.usefixtures("literal_resolver")
async def test_probe_host_times_out() -> None:
    transport = MagicMock()
    loop = asyncio.get_running_loop()

    async def endpoint(factory: Any, **kwargs: Any) -> tuple[MagicMock, Any]:
        return transport, factory()

    with patch.object(loop, "create_datagram_endpoint", side_effect=endpoint):
        assert await async_probe_host("192.0.2.10", listen_time=0.01) is None
    transport.sendto.assert_called_once()
    transport.close.assert_called_once()


@pytest.mark.usefixtures("literal_resolver")
async def test_probe_host_skips_when_port_busy() -> None:
    """Replies are broadcast to 15103, so an ephemeral port would never get one."""
    loop = asyncio.get_running_loop()
    with patch.object(loop, "create_datagram_endpoint", side_effect=OSError("in use")) as create:
        assert await async_probe_host("192.0.2.10", listen_time=0.01) is None
    create.assert_called_once()


async def test_probe_host_resolves_dns_name() -> None:
    """A DNS name is resolved per probe; the reply carries the source address (FR-LIB-010)."""
    transport = MagicMock()
    loop = asyncio.get_running_loop()
    resolved = [(2, 2, 17, "", ("192.0.2.30", 15103))]

    async def endpoint(factory: Any, **kwargs: Any) -> tuple[MagicMock, Any]:
        protocol = factory()
        protocol.datagram_received(b"reply", ("192.0.2.30", 15103))
        return transport, protocol

    with (
        patch.object(loop, "getaddrinfo", return_value=resolved) as resolve,
        patch.object(loop, "create_datagram_endpoint", side_effect=endpoint),
    ):
        reply = await async_probe_host("kettle.example", listen_time=1)
    assert resolve.call_args.args[0] == "kettle.example"
    assert transport.sendto.call_args.args[1] == ("192.0.2.30", 15103)
    assert reply == DiscoveryReply("192.0.2.30", b"reply")


async def test_probe_host_unresolvable_name() -> None:
    loop = asyncio.get_running_loop()
    with (
        patch.object(loop, "getaddrinfo", side_effect=OSError("no such host")),
        patch.object(loop, "create_datagram_endpoint") as create,
    ):
        assert await async_probe_host("missing.example", listen_time=0.01) is None
    create.assert_not_called()
