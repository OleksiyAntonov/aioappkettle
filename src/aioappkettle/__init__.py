# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Asynchronous local-only client for AppKettle Wi-Fi kettles."""

from __future__ import annotations

from .across import AcrossReply, Api, build_across, parse_across, parse_device_info, parse_status
from .address import normalize_host
from .calibration import CalibrationPoint, VolumeCalibration
from .client import AppKettleClient, validate_kettle_name
from .discovery import (
    DiscoveryReply,
    async_discover,
    async_probe_host,
    build_probe,
    parse_discovery_reply,
)
from .exceptions import (
    AppKettleCommandRejectedError,
    AppKettleConnectionError,
    AppKettleError,
    AppKettleIdentityError,
    AppKettleNotSupportedError,
    AppKettleProtocolError,
    AppKettleTimeoutError,
)
from .models import KettleDeviceInfo, KettleInfo, KettleState, KettleStatus, ProtocolEvent

__all__ = [
    "AcrossReply",
    "Api",
    "AppKettleClient",
    "AppKettleCommandRejectedError",
    "AppKettleConnectionError",
    "AppKettleError",
    "AppKettleIdentityError",
    "AppKettleNotSupportedError",
    "AppKettleProtocolError",
    "AppKettleTimeoutError",
    "CalibrationPoint",
    "DiscoveryReply",
    "KettleDeviceInfo",
    "KettleInfo",
    "KettleState",
    "KettleStatus",
    "ProtocolEvent",
    "VolumeCalibration",
    "async_discover",
    "async_probe_host",
    "build_across",
    "build_probe",
    "normalize_host",
    "parse_across",
    "parse_device_info",
    "parse_discovery_reply",
    "parse_status",
    "validate_kettle_name",
]

__version__ = "0.2.0"
