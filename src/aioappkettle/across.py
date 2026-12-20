# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Binary "Across" layer carried as hexadecimal text in ``data2``/``data3``.

Layout (design §3.2), before byte stuffing::

    AA | length (2) | prefix (2) | message ID (6) | serial (1) | API (1) |
    retain (2) | content | checksum (1)

``length`` counts the bytes from ``prefix`` up to and including the checksum.
Every ``0xAA`` after the head byte is followed by a stuffed ``0x55``. The
checksum is the inverted low byte of the sum of the stuffed bytes between the
head and the checksum. The layout and API codes follow the public description
of the MIT-licensed reference implementation (design §3); they are not yet
verified against the owner's kettle (OP-1).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
import math
from typing import Final

from .exceptions import AppKettleNotSupportedError, AppKettleProtocolError
from .models import KettleDeviceInfo, KettleState, KettleStatus

HEAD: Final = 0xAA
_STUFF: Final = 0x55
PREFIX_OPERATIONAL: Final = b"\x00\x00"
MESSAGE_ID: Final = bytes(6)
RETAIN: Final = b"\x00\x00"
ACK_OK: Final = 0xC8
"""First content byte of a reply that accepts a command."""

# Head, length, prefix, message ID, serial, API, retain and checksum.
_MIN_FRAME: Final = 1 + 2 + 2 + 6 + 1 + 1 + 2 + 1
STATUS_CONTENT_LENGTH: Final = 10
STATUS_MIN_CONTENT_LENGTH: Final = STATUS_CONTENT_LENGTH - 2


class Api(StrEnum):
    """API codes used by this library (two uppercase hexadecimal digits).

    This enum is also the allowlist for outgoing requests. Except for the
    explicit literal-name setting, configuration commands are not listed
    (SR-007).
    """

    GET_DEVICE_INFO = "33"
    GET_STATUS = "36"
    START_BOIL = "39"
    STOP_BOIL = "3A"
    KETTLE_ON = "41"
    STANDBY = "42"
    SET_NAME = "45"
    START_KEEP_WARM = "4A"


_SUPPORTED_REQUEST_APIS: Final = frozenset(int(api, 16) for api in Api)


_STATES: Final = {
    0: KettleState.OFF_BASE,
    1: KettleState.NEEDS_RESEAT,
    2: KettleState.STANDBY,
    3: KettleState.READY,
    4: KettleState.HEATING,
    5: KettleState.KEEP_WARM,
}


@dataclass(frozen=True, slots=True)
class AcrossReply:
    """One decoded Across frame received from the kettle."""

    serial: int
    api: str
    content: bytes

    @property
    def accepted(self) -> bool:
        """Return whether the reply acknowledges a command."""
        return bool(self.content) and self.content[0] == ACK_OK


def _stuff(data: bytes) -> bytes:
    return data.replace(bytes([HEAD]), bytes([HEAD, _STUFF]))


def _unstuff(data: bytes) -> bytes:
    return data.replace(bytes([HEAD, _STUFF]), bytes([HEAD]))


def checksum(stuffed: bytes) -> int:
    """Return the checksum over the stuffed bytes after the head."""
    return (sum(stuffed) ^ 0xFF) & 0xFF


def build_across(api: str, serial: int, content: bytes = b"") -> str:
    """Encode one request as uppercase hexadecimal text for ``data2``."""
    api_code = int(api, 16)
    if api_code not in _SUPPORTED_REQUEST_APIS:
        raise AppKettleNotSupportedError(f"API {api_code:02X} is not supported by this library")
    if not 1 <= serial <= 0xFF:  # noqa: PLR2004
        raise ValueError("serial must be between 1 and 255")
    prefix = b"\x01\x00" if api_code == int(Api.SET_NAME, 16) else PREFIX_OPERATIONAL
    message = prefix + MESSAGE_ID + bytes([serial, api_code]) + RETAIN + content
    stuffed = _stuff((len(message) + 1).to_bytes(2, "big") + message)
    frame = bytes([HEAD]) + stuffed + _stuff(bytes([checksum(stuffed)]))
    return frame.hex().upper()


def parse_across(text: str) -> AcrossReply:
    """Decode the hexadecimal ``data3`` text of a reply.

    The reply checksum is not verified because the kettle's reply checksum
    has not been observed yet (OP-1).
    """
    try:
        raw = bytes.fromhex(text)
    except ValueError as err:
        raise AppKettleProtocolError("Across data is not hexadecimal") from err
    if not raw or raw[0] != HEAD:
        raise AppKettleProtocolError("Across head byte is missing")
    data = bytes([HEAD]) + _unstuff(raw[1:])
    if len(data) < _MIN_FRAME:
        raise AppKettleProtocolError("Across frame is too short")
    return AcrossReply(serial=data[11], api=f"{data[12]:02X}", content=data[15:-1])


def parse_device_info(content: bytes) -> KettleDeviceInfo:
    """Decode observed API 33 fields, leaving the fourth field opaque (FR-LIB-017)."""
    if not content or content[0] != ACK_OK:
        raise AppKettleProtocolError("Device information acknowledgement is missing")
    offset = 1

    def read_field() -> bytes:
        nonlocal offset
        if offset >= len(content):
            raise AppKettleProtocolError("Device information field length is missing")
        length = content[offset]
        offset += 1
        if offset + length > len(content):
            raise AppKettleProtocolError("Device information field is truncated")
        value = content[offset : offset + length]
        offset += length
        return value

    fields = [read_field() for _ in range(3)]
    try:
        wifi_ssid = fields[1].decode("utf-8") or None
        mcu_version = fields[2].decode("ascii") or None
    except UnicodeDecodeError as err:
        raise AppKettleProtocolError("Device information text has invalid encoding") from err
    if mcu_version is not None and not mcu_version.isprintable():
        raise AppKettleProtocolError("MCU version contains non-printable characters")
    rated_power_w = None
    if offset < len(content):
        read_field()
        power = read_field()
        if power and not power.isdigit():
            raise AppKettleProtocolError("Device information power is not decimal")
        rated_power_w = int(power) if power else None
    return KettleDeviceInfo(
        wifi_ssid=wifi_ssid, mcu_version=mcu_version, rated_power_w=rated_power_w
    )


def build_boil_content(target_temperature_c: int, keep_warm_min: int) -> bytes:
    """Return boil type, target, keep-warm, brew time and delay (one byte each)."""
    return bytes([0, target_temperature_c, keep_warm_min, 0, 0])


def parse_status(content: bytes, *, previous_on_base: bool | None = None) -> KettleStatus:
    """Decode a status block, with or without a leading acknowledgement byte.

    Layout: pad, state, keep-warm seconds (2), temperature, target
    temperature, raw water level (2), pad (2). Off the base, temperature and
    water level are unknown (SR-006). The water level is also unknown while
    the kettle needs reseating and is not in millilitres (design §3.3). The
    status may omit up to two trailing padding bytes. Standby does not establish
    base position: callers may pass the previous confirmed position, otherwise
    temperature and water level remain unknown.
    """
    if content and content[0] == ACK_OK:
        content = content[1:]
    if len(content) < STATUS_MIN_CONTENT_LENGTH:
        raise AppKettleProtocolError("Status block is too short")
    if len(content) > STATUS_CONTENT_LENGTH:
        raise AppKettleProtocolError("Status block is too long")
    state = _STATES.get(content[1], KettleState.UNKNOWN)
    keep_warm_s = int.from_bytes(content[2:4], "big")
    on_base: bool | None
    if state is KettleState.OFF_BASE:
        on_base = False
    elif state in {
        KettleState.NEEDS_RESEAT,
        KettleState.READY,
        KettleState.HEATING,
        KettleState.KEEP_WARM,
    }:
        on_base = True
    elif state in {KettleState.STANDBY, KettleState.UNKNOWN}:
        on_base = previous_on_base
    else:
        on_base = None
    has_readings = on_base is True and state is not KettleState.UNKNOWN
    return KettleStatus(
        state=state,
        temperature_c=content[4] if has_readings else None,
        target_temperature_c=content[5],
        water_level_raw=(
            int.from_bytes(content[6:8], "big")
            if has_readings and state is not KettleState.NEEDS_RESEAT
            else None
        ),
        keep_warm_remaining_min=math.ceil(keep_warm_s / 60),
        state_code=content[1],
        on_base=on_base,
        keep_warm_remaining_s=keep_warm_s,
    )
