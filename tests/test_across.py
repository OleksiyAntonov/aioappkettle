# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Across tests for FR-LIB-003/004, FR-LIB-014..016 and FR-LIB-020."""

from __future__ import annotations

import pytest

from aioappkettle import (
    AppKettleNotSupportedError,
    AppKettleProtocolError,
    KettleState,
    parse_device_info,
)
from aioappkettle.across import Api, build_across, checksum, parse_across, parse_status


def test_build_layout_and_checksum() -> None:
    frame = build_across(Api.GET_STATUS, 1)
    # Length 0x0D, prefix, message ID, serial 1, API 36, retain; ~(0x0D + 0x01 + 0x36).
    assert frame == "AA000D000000000000000001360000BB"
    assert checksum(bytes.fromhex(frame[2:-2])) == 0xBB


def test_request_encoder_has_closed_allowlist() -> None:
    expected = {"33", "36", "39", "3A", "41", "42", "45", "4A"}
    assert {api.value for api in Api} == expected
    assert {parse_across(build_across(api, 1)).api for api in Api} == expected


def test_name_request_uses_verified_prefix() -> None:
    """FR-LIB-019: API 45 alone uses 0100, preserving the operational profile."""
    content = b"\x04\x06Test-1"
    frame = build_across(Api.SET_NAME, 4, content)
    raw = bytes.fromhex(frame)
    assert raw[3:5] == b"\x01\x00"
    assert raw[11:15] == b"\x04\x45\x00\x00"
    assert parse_across(frame).content == content
    assert int.from_bytes(raw[1:3]) == len(raw) - 3
    assert checksum(raw[1:-1]) == raw[-1]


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
    with pytest.raises(AppKettleNotSupportedError, match="not supported"):
        build_across(api, 1, content)


@pytest.mark.parametrize("api", ["3E", "3F", "46", "52", "53", "0x3e", "003f", " 46 "])
@pytest.mark.parametrize("content", [b"", b"\x00\x01"])
def test_avoided_commands_cannot_be_encoded(api: str, content: bytes) -> None:
    with pytest.raises(AppKettleNotSupportedError, match="not supported"):
        build_across(api, 1, content)


@pytest.mark.parametrize(
    "api",
    [
        "31",
        "3B",
        "3C",
        "3D",
        "43",
        "44",
        "48",
        "49",
        "0x31",
        "003B",
        " 43 ",
    ],
)
@pytest.mark.parametrize("content", [b"", b"\x00\x01"])
def test_deprecated_and_out_of_scope_commands_cannot_be_encoded(api: str, content: bytes) -> None:
    with pytest.raises(AppKettleNotSupportedError, match="not supported"):
        build_across(api, 1, content)


@pytest.mark.parametrize("api", ["FF", "0xFF", "0100"])
def test_unknown_commands_cannot_be_encoded(api: str) -> None:
    with pytest.raises(AppKettleNotSupportedError, match="not supported"):
        build_across(api, 1)


def test_unsupported_command_is_rejected_before_serial_validation() -> None:
    with pytest.raises(AppKettleNotSupportedError, match="not supported"):
        build_across("31", 0)


@pytest.mark.parametrize(
    ("text", "match"), [("zz", "hexadecimal"), ("00", "head"), ("AA00", "short")]
)
def test_parse_errors(text: str, match: str) -> None:
    with pytest.raises(AppKettleProtocolError, match=match):
        parse_across(text)


def test_device_info_fields() -> None:
    info = parse_device_info(b"\xc8\x01x\x0bexample-net\x031.7\x03a\xffb\x041500")
    assert info.wifi_ssid == "example-net"
    assert info.mcu_version == "1.7"
    assert info.rated_power_w == 1500
    empty = parse_device_info(b"\xc8\x00\x00\x00")
    assert empty.wifi_ssid is None
    assert empty.mcu_version is None
    assert empty.rated_power_w is None
    assert parse_device_info(b"\xc8\x00\x00\x00\x00\x00").rated_power_w is None


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"\x00",
        b"\xc8",
        b"\xc8\x02x",
        b"\xc8\x00\x01\xff\x00",
        b"\xc8\x00\x00\x01\x05",
        b"\xc8\x00\x00\x00\x02x",
        b"\xc8\x00\x00\x00\x00",
        b"\xc8\x00\x00\x00\x00\x02x",
        b"\xc8\x00\x00\x00\x00\x02x1",
    ],
)
def test_device_info_invalid(content: bytes) -> None:
    with pytest.raises(AppKettleProtocolError):
        parse_device_info(content)


@pytest.mark.parametrize("prefix", ["", "C8"])
def test_parse_status_heating(prefix: str) -> None:
    status = parse_status(bytes.fromhex(prefix + "000400005B6402290000"))
    assert status.state is KettleState.HEATING
    assert status.temperature_c == 0x5B
    assert status.target_temperature_c == 100
    assert status.water_level_raw == 0x229
    assert status.keep_warm_remaining_min == 0


def test_parse_status_strips_ack_and_rejects_extra_bytes() -> None:
    content = bytes.fromhex("00020000146400000000")
    assert parse_status(b"\xc8" + content).state is KettleState.STANDBY

    with pytest.raises(AppKettleProtocolError, match="too long"):
        parse_status(b"\xc8" + content + b"\x00")


def test_parse_status_keep_warm_rounds_up() -> None:
    status = parse_status(bytes.fromhex("0005003D50640344"))
    assert status.state is KettleState.KEEP_WARM
    assert status.keep_warm_remaining_min == 2
    assert status.keep_warm_remaining_s == 61


def test_parse_status_standby_requires_position_context() -> None:
    content = bytes.fromhex("00020000146400000000")
    unknown = parse_status(content)
    assert unknown.state is KettleState.STANDBY
    assert unknown.on_base is None
    assert unknown.temperature_c is None
    assert unknown.water_level_raw is None

    seated = parse_status(content, previous_on_base=True)
    assert seated.on_base is True
    assert seated.temperature_c == 20
    assert seated.water_level_raw == 0

    removed = parse_status(content, previous_on_base=False)
    assert removed.on_base is False
    assert removed.temperature_c is None
    assert removed.water_level_raw is None


def test_parse_status_off_base_hides_readings() -> None:
    status = parse_status(bytes.fromhex("00000000106400000000"))
    assert status.state is KettleState.OFF_BASE
    assert status.on_base is False
    assert status.temperature_c is None
    assert status.water_level_raw is None


def test_parse_status_needs_reseat() -> None:
    """Code 1 is shown as "000" on the base after power-on (owner observation)."""
    status = parse_status(bytes.fromhex("00010000106401A6"))
    assert status.state is KettleState.NEEDS_RESEAT
    assert status.on_base is True
    assert status.state_code == 1
    assert status.temperature_c == 16
    assert status.water_level_raw is None


def test_parse_status_unknown_state_and_short_block() -> None:
    unknown = parse_status(bytes.fromhex("00070000106401A6"))
    assert unknown.state is KettleState.UNKNOWN
    assert unknown.state_code == 7
    assert unknown.on_base is None
    assert unknown.temperature_c is None
    assert unknown.water_level_raw is None
    unknown_after_removal = parse_status(bytes.fromhex("00070000106401A6"), previous_on_base=False)
    assert unknown_after_removal.on_base is False
    assert unknown_after_removal.temperature_c is None
    unknown_on_base = parse_status(bytes.fromhex("00070000106401A6"), previous_on_base=True)
    assert unknown_on_base.on_base is True
    assert unknown_on_base.temperature_c is None
    assert unknown_on_base.water_level_raw is None
    with pytest.raises(AppKettleProtocolError, match="short"):
        parse_status(b"\x00")
