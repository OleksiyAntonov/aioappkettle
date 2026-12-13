# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""UDP broadcast discovery of kettles on the local network."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
import json
import logging
import socket
from typing import Any

from .const import (
    DEFAULT_TIMEOUT,
    DISCOVERY_PORT,
    DISCOVERY_PROBE_PREFIX,
    DISCOVERY_PROBE_SUFFIX,
    DISCOVERY_PROBE_TIME_FORMAT,
)
from .exceptions import AppKettleProtocolError
from .models import KettleInfo

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DiscoveryReply:
    """Raw reply received from a kettle.

    Use :func:`parse_discovery_reply` to decode it. The layout was observed on
    one kettle (firmware 0.4.9); the meaning of ``deviceStatus`` is only partly
    known (design open point OP-2).
    """

    host: str
    payload: bytes


def build_probe(now: datetime) -> bytes:
    """Build the discovery probe for the given local time."""
    stamp = now.strftime(DISCOVERY_PROBE_TIME_FORMAT)
    return f"{DISCOVERY_PROBE_PREFIX}{stamp}{DISCOVERY_PROBE_SUFFIX}".encode()


# Fields of the ``#``-separated reply; see the reference implementation
# Michael-Hutchinson/appkettle (MIT), ``src/discovery.ts``. Observed example
# (identifiers replaced): ``GD0-00000-abcd#123456##0.4.9#&&1#0000#{...}``.
# Fields 1, 2, 4 and 5 have no known meaning and are not decoded.
_REPLY_MIN_PARTS = 7
_PART_IMEI = 0
_PART_FIRMWARE = 3
_PART_DETAILS = 6

# ``deviceStatus`` is 10 bytes as 20 hex digits (design §3.3, hypothesis):
# byte 1 is 0 while the kettle is off its base, bytes 6-7 are the raw
# big-endian water level.
_STATUS_HEX_LENGTH = 20
_STATUS_BYTE_STATE = 1
_STATUS_SLICE_LEVEL = slice(6, 8)

# One probe at a time per process, so that replies on the shared discovery
# port cannot be consumed by a concurrent probe for another kettle.
_PROBE_LOCK = asyncio.Lock()


def _optional_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return value.strip() or None


def _decode_device_status(value: Any) -> tuple[bool | None, int | None]:
    """Return ``(on_base, water_level_raw)``; unknown layouts yield ``None``."""
    if not isinstance(value, str) or len(value) != _STATUS_HEX_LENGTH:
        return None, None
    try:
        status = bytes.fromhex(value)
    except ValueError:
        return None, None
    on_base = status[_STATUS_BYTE_STATE] != 0
    level = int.from_bytes(status[_STATUS_SLICE_LEVEL], "big") if on_base else None
    return on_base, level


def parse_discovery_reply(reply: DiscoveryReply) -> KettleInfo:
    """Decode a discovery reply; raise :class:`AppKettleProtocolError` if malformed.

    Unknown or empty fields become ``None``; no value is guessed (SR-006).
    """
    try:
        text = reply.payload.decode("utf-8")
    except UnicodeDecodeError as err:
        raise AppKettleProtocolError("Discovery reply is not UTF-8 text") from err
    if text.startswith(DISCOVERY_PROBE_PREFIX):
        raise AppKettleProtocolError("Datagram is a discovery probe, not a reply")
    parts = text.split("#")
    if len(parts) < _REPLY_MIN_PARTS:
        raise AppKettleProtocolError("Discovery reply has too few fields")
    imei = parts[_PART_IMEI].strip()
    if not imei or not imei.isascii() or not imei.isprintable() or " " in imei:
        raise AppKettleProtocolError("Discovery reply does not start with an IMEI")
    # The JSON part may itself contain the separator.
    raw_details = "#".join(parts[_PART_DETAILS:]).strip()
    try:
        details = json.loads(raw_details) if raw_details else {}
    except ValueError as err:
        raise AppKettleProtocolError("Discovery reply details are not JSON") from err
    if not isinstance(details, dict):
        raise AppKettleProtocolError("Discovery reply details are not a JSON object")
    on_base, water_level_raw = _decode_device_status(details.get("deviceStatus"))
    name = details.get("AP_ssid")
    return KettleInfo(
        imei=imei,
        host=reply.host,
        firmware_version=_optional_text(parts[_PART_FIRMWARE]),
        # ``devRouter`` is the Wi-Fi network the kettle joined; ``AP_ssid`` is
        # the kettle's own setup access point name.
        wifi_ssid=_optional_text(details.get("devRouter")),
        on_base=on_base,
        water_level_raw=water_level_raw,
        details=details,
        name=name if isinstance(name, str) and name.strip() else None,
    )


class _DiscoveryProtocol(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.replies: list[DiscoveryReply] = []

    def datagram_received(self, data: bytes, addr: tuple[str | object, int]) -> None:
        if data.startswith(DISCOVERY_PROBE_PREFIX.encode()):
            return
        host = str(addr[0])
        _LOGGER.debug("Discovery reply from %s (%d bytes)", host, len(data))
        self.replies.append(DiscoveryReply(host=host, payload=data))


async def async_discover(
    listen_time: float = DEFAULT_TIMEOUT,
    broadcast_address: str = "255.255.255.255",
) -> list[DiscoveryReply]:
    """Broadcast one probe and collect replies for ``listen_time`` seconds.

    Kettles answer with a broadcast to UDP 15103 of their own subnet, so the
    socket listens on that port and only kettles in the same broadcast domain
    are found. Returns an empty list when the port is busy.
    """
    loop = asyncio.get_running_loop()
    async with _PROBE_LOCK:
        try:
            transport, protocol = await loop.create_datagram_endpoint(
                _DiscoveryProtocol,
                local_addr=("0.0.0.0", DISCOVERY_PORT),
                family=socket.AF_INET,
                allow_broadcast=True,
            )
        except OSError:
            _LOGGER.debug("Discovery port %s is busy; discovery skipped", DISCOVERY_PORT)
            return []
        try:
            transport.sendto(
                build_probe(datetime.now().astimezone()), (broadcast_address, DISCOVERY_PORT)
            )
            await asyncio.sleep(listen_time)
        finally:
            transport.close()
    return protocol.replies


class _HostProbeProtocol(asyncio.DatagramProtocol):
    """Wait for the first non-probe datagram from one of the host's addresses."""

    def __init__(self, addresses: frozenset[str]) -> None:
        self.addresses = addresses
        self.reply: asyncio.Future[DiscoveryReply] = asyncio.get_running_loop().create_future()

    def datagram_received(self, data: bytes, addr: tuple[str | object, int]) -> None:
        source = str(addr[0])
        if source not in self.addresses or data.startswith(DISCOVERY_PROBE_PREFIX.encode()):
            return
        if not self.reply.done():
            self.reply.set_result(DiscoveryReply(host=source, payload=data))


async def _async_resolve_ipv4(host: str) -> list[str]:
    """Resolve ``host`` (address or DNS name) to IPv4 addresses; empty if unresolvable."""
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(
            host, DISCOVERY_PORT, family=socket.AF_INET, type=socket.SOCK_DGRAM
        )
    except OSError:
        _LOGGER.debug("Cannot resolve %s; probe skipped", host)
        return []
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


async def async_probe_host(
    host: str, listen_time: float = DEFAULT_TIMEOUT
) -> DiscoveryReply | None:
    """Send one discovery probe to ``host`` and return its reply, or ``None``.

    The probe is the same read-only datagram as the broadcast discovery. Even a
    unicast probe is answered with a broadcast to UDP 15103 of the kettle's
    subnet, so a reply is only received when this host is in that broadcast
    domain. ``host`` may be a DNS name; it is resolved for every probe and the
    reply carries the address it came from. Returns ``None`` when the name
    cannot be resolved, the discovery port is busy or no reply arrives.
    """
    addresses = await _async_resolve_ipv4(host)
    if not addresses:
        return None
    loop = asyncio.get_running_loop()
    async with _PROBE_LOCK:
        try:
            transport, protocol = await loop.create_datagram_endpoint(
                lambda: _HostProbeProtocol(frozenset(addresses)),
                local_addr=("0.0.0.0", DISCOVERY_PORT),
                family=socket.AF_INET,
            )
        except OSError:
            _LOGGER.debug("Discovery port %s is busy; probe skipped", DISCOVERY_PORT)
            return None
        try:
            transport.sendto(
                build_probe(datetime.now().astimezone()), (addresses[0], DISCOVERY_PORT)
            )
            async with asyncio.timeout(listen_time):
                return await protocol.reply
        except TimeoutError:
            return None
        finally:
            transport.close()
