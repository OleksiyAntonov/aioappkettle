# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for the Across layer (FR-LIB-003, FR-LIB-004, FR-LIB-014 to FR-LIB-016)."""

from __future__ import annotations

import pytest

from aioappkettle import AppKettleNotSupportedError, AppKettleProtocolError, KettleState
from aioappkettle.across import Api, build_across, checksum, parse_across, parse_status


def test_build_layout_and_checksum() -> None:
    frame = build_across(Api.GET_STATUS, 1)
    # Length 0x0D, prefix, message ID, serial 1, API 36, retain; ~(0x0D + 0x01 + 0x36).
    assert frame == "AA000D000000000000000001360000BB"
    assert checksum(bytes.fromhex(frame[2:-2])) == 0xBB


def test_round_trip_with_stuffing() -> None:
    frame = build_across(Api.START_BOIL, 0xAA, bytes([0, 0xAA, 0, 0, 0]))
    assert frame.count("AA55") == 2
    reply = parse_across(frame)
    assert reply.serial == 0xAA
    assert reply.api == "39"
    assert reply.content == bytes([0, 0xAA, 0, 0, 0])
    assert not reply.accepted


def test_serial_range() -> None:
    with pytest.raises(ValueError, match="serial"):
        build_across(Api.STOP_BOIL, 0)


@pytest.mark.parametrize("api", ["35", "47", "0x35", "0X47", "0035", " 47 "])
@pytest.mark.parametrize("content", [b"", b"\x00\x01"])
def test_forbidden_commands_cannot_be_encoded(api: str, content: bytes) -> None:
    with pytest.raises(AppKettleNotSupportedError, match="forbidden"):
        build_across(api, 1, content)


@pytest.mark.parametrize("api", ["3E", "3F", "46", "52", "53", "0x3e", "003f", " 46 "])
@pytest.mark.parametrize("content", [b"", b"\x00\x01"])
def test_avoided_commands_cannot_be_encoded(api: str, content: bytes) -> None:
    with pytest.raises(AppKettleNotSupportedError, match="unsupported"):
        build_across(api, 1, content)


@pytest.mark.parametrize(
    ("text", "match"), [("zz", "hexadecimal"), ("00", "head"), ("AA00", "short")]
)
def test_parse_errors(text: str, match: str) -> None:
    with pytest.raises(AppKettleProtocolError, match=match):
        parse_across(text)


@pytest.mark.parametrize("prefix", ["", "C8"])
def test_parse_status_heating(prefix: str) -> None:
    status = parse_status(bytes.fromhex(prefix + "000400005B6402290000"))
    assert status.state is KettleState.HEATING
    assert status.temperature_c == 0x5B
    assert status.target_temperature_c == 100
    assert status.water_level_raw == 0x229
    assert status.keep_warm_remaining_min == 0


def test_parse_status_keep_warm_rounds_up() -> None:
    status = parse_status(bytes.fromhex("0005003D50640344"))
    assert status.state is KettleState.KEEP_WARM
    assert status.keep_warm_remaining_min == 2


def test_parse_status_off_base_hides_readings() -> None:
    status = parse_status(bytes.fromhex("00000000106400000000"))
    assert status.state is KettleState.OFF_BASE
    assert status.temperature_c is None
    assert status.water_level_raw is None


def test_parse_status_needs_reseat() -> None:
    """Code 1 is shown as "000" on the base after power-on (owner observation)."""
    status = parse_status(bytes.fromhex("00010000106401A6"))
    assert status.state is KettleState.NEEDS_RESEAT
    assert status.state_code == 1
    assert status.temperature_c == 16
    assert status.water_level_raw is None


def test_parse_status_unknown_state_and_short_block() -> None:
    unknown = parse_status(bytes.fromhex("00070000106401A6"))
    assert unknown.state is KettleState.UNKNOWN
    assert unknown.state_code == 7
    with pytest.raises(AppKettleProtocolError, match="short"):
        parse_status(b"\x00")
