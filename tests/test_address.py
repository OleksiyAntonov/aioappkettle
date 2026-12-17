# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for kettle address validation (FR-LIB-010)."""

from __future__ import annotations

import pytest

from aioappkettle import normalize_host


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        (" 192.0.2.10 ", "192.0.2.10"),
        ("Kettle.Example.", "kettle.example"),
        ("iot-kettle", "iot-kettle"),
        ("kettle-01.iot.example", "kettle-01.iot.example"),
    ],
)
def test_normalize_host_accepts_ipv4_and_dns_names(host: str, expected: str) -> None:
    assert normalize_host(host) == expected


@pytest.mark.parametrize(
    "host",
    [
        "",
        "   ",
        "192.0.2.300",
        "192.0.2",
        "192.000.2.10",
        "2001:db8::1",
        "http://192.0.2.10",
        "kettle example",
        "-kettle.example",
        "kettle-.example",
        "kettle..example",
        "kettle_1.example",
        f"{'a' * 64}.example",
        "a." * 127 + "a",
    ],
)
def test_normalize_host_rejects_invalid(host: str) -> None:
    with pytest.raises(ValueError, match="host"):
        normalize_host(host)
