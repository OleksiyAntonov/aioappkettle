# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Outer wire frame: ``##00<len>{json}&&``.

The length field is the JSON payload length in bytes, written as two lowercase
hexadecimal digits. Payloads that do not fit are rejected rather than
truncated.
"""

from __future__ import annotations

import json
from typing import Any

from .const import FRAME_PREFIX, FRAME_SUFFIX
from .exceptions import AppKettleProtocolError

_LENGTH_DIGITS = 2
_MAX_PAYLOAD = 0xFF


def encode_frame(payload: dict[str, Any]) -> bytes:
    """Encode a JSON payload into one wire frame."""
    body = json.dumps(payload, separators=(",", ":")).encode()
    if len(body) > _MAX_PAYLOAD:
        msg = f"Payload of {len(body)} bytes exceeds the {_MAX_PAYLOAD}-byte frame limit"
        raise AppKettleProtocolError(msg)
    return FRAME_PREFIX + f"{len(body):02x}".encode() + body + FRAME_SUFFIX


def decode_frame(frame: bytes) -> dict[str, Any]:
    """Decode one complete wire frame into its JSON payload."""
    if not frame.startswith(FRAME_PREFIX) or not frame.endswith(FRAME_SUFFIX):
        raise AppKettleProtocolError("Frame delimiters are missing")
    header_end = len(FRAME_PREFIX) + _LENGTH_DIGITS
    body = frame[header_end : -len(FRAME_SUFFIX)]
    try:
        declared = int(frame[len(FRAME_PREFIX) : header_end], 16)
    except ValueError as err:
        raise AppKettleProtocolError("Frame length is not hexadecimal") from err
    if declared != len(body):
        msg = f"Frame declares {declared} bytes but carries {len(body)}"
        raise AppKettleProtocolError(msg)
    try:
        payload = json.loads(body)
    except ValueError as err:
        raise AppKettleProtocolError("Frame payload is not valid JSON") from err
    if not isinstance(payload, dict):
        raise AppKettleProtocolError("Frame payload is not a JSON object")
    return payload


def split_frames(buffer: bytes) -> tuple[list[bytes], bytes]:
    """Split a receive buffer into complete frames and the unfinished rest."""
    frames: list[bytes] = []
    while True:
        start = buffer.find(FRAME_PREFIX)
        if start < 0:
            return frames, b""
        end = buffer.find(FRAME_SUFFIX, start + len(FRAME_PREFIX))
        if end < 0:
            return frames, buffer[start:]
        frames.append(buffer[start : end + len(FRAME_SUFFIX)])
        buffer = buffer[end + len(FRAME_SUFFIX) :]
