# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for the outer wire frame codec (FR-LIB-001)."""

from __future__ import annotations

import pytest

from aioappkettle import AppKettleProtocolError
from aioappkettle.frame import decode_frame, encode_frame, split_frames


def test_round_trip() -> None:
    payload = {"app_cmd": "62", "imei": "123", "SubDev": "", "data2": "AA00"}
    frame = encode_frame(payload)
    assert frame.startswith(b"##00")
    assert frame.endswith(b"&&")
    assert decode_frame(frame) == payload


def test_length_field_is_two_hex_digits() -> None:
    frame = encode_frame({"a": "b"})
    assert frame[4:6] == b"09"


def test_oversized_payload_is_rejected() -> None:
    with pytest.raises(AppKettleProtocolError, match="exceeds"):
        encode_frame({"data2": "A" * 300})


@pytest.mark.parametrize(
    ("frame", "match"),
    [
        (b'{"a":1}&&', "delimiters"),
        (b'##0007{"a":1}', "delimiters"),
        (b'##00zz{"a":1}&&', "hexadecimal"),
        (b'##0009{"a":1}&&', "declares"),
        (b"##0003abc&&", "JSON"),
        (b"##0002[]&&", "object"),
    ],
)
def test_invalid_frames(frame: bytes, match: str) -> None:
    with pytest.raises(AppKettleProtocolError, match=match):
        decode_frame(frame)


def test_split_frames_keeps_partial_rest() -> None:
    first = encode_frame({"a": 1})
    second = encode_frame({"b": 2})
    frames, rest = split_frames(b"noise" + first + second[:5])
    assert frames == [first]
    assert rest == second[:5]


def test_split_frames_without_prefix_drops_noise() -> None:
    assert split_frames(b"noise") == ([], b"")
