# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Data models exposed by aioappkettle."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


@dataclass(frozen=True, slots=True)
class ProtocolEvent:
    """Privacy-safe transport observation; no addresses, identifiers or raw frames."""

    event: str
    time: str
    monotonic_s: float
    session: int
    data: Mapping[str, str | int | float | bool | None]


class KettleState(StrEnum):
    """Operating state reported by the kettle."""

    OFF_BASE = "off_base"
    # Code 1: base display "000" after power-on until the kettle is lifted and set back.
    NEEDS_RESEAT = "needs_reseat"
    STANDBY = "standby"
    READY = "ready"
    HEATING = "heating"
    KEEP_WARM = "keep_warm"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class KettleStatus:
    """Snapshot of the kettle status.

    ``None`` means the value was not reported; it is never replaced by a
    default, so callers can distinguish unknown from zero.
    ``water_level_raw`` is the uncalibrated level sensor value, not
    millilitres; :class:`~aioappkettle.calibration.VolumeCalibration`
    converts it (FR-LIB-008). ``state_code`` is the raw state byte, kept so
    that undocumented codes behind :attr:`KettleState.UNKNOWN` can be
    identified (FR-LIB-004). ``on_base`` is the last position established by
    the status sequence; it is unknown when standby arrives without a known
    preceding position.
    """

    state: KettleState
    temperature_c: int | None
    target_temperature_c: int | None
    water_level_raw: int | None
    keep_warm_remaining_min: int | None
    state_code: int | None = None
    on_base: bool | None = None
    keep_warm_remaining_s: int | None = None


@dataclass(frozen=True, slots=True)
class KettleInfo:
    """Identity and network details from a discovery reply (FR-LIB-006).

    The reply layout follows the MIT-licensed reference implementation and was
    observed on one kettle (OP-2). ``None`` means not reported. ``wifi_ssid``
    is the joined network (``devRouter``). ``details`` holds the decoded JSON
    part unchanged for diagnostics.

    ``on_base`` and ``water_level_raw`` are decoded from ``deviceStatus``
    following the observed hypothesis (design §3.3): the raw level is an
    uncalibrated sensor value (FR-LIB-008 converts it to millilitres) and is
    ``None`` while the kettle is off its base.
    """

    imei: str
    host: str
    firmware_version: str | None = None
    wifi_ssid: str | None = None
    on_base: bool | None = None
    water_level_raw: int | None = None
    details: Mapping[str, Any] = field(default_factory=dict)
    name: str | None = None
    """Literal ``AP_ssid``; no prefix is added or removed (FR-LIB-019)."""


@dataclass(frozen=True, slots=True)
class KettleDeviceInfo:
    """Observed API 33 fields; power is the reported nominal rating, not a measurement."""

    wifi_ssid: str | None
    mcu_version: str | None
    rated_power_w: int | None = None
