# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Protocol constants for the AppKettle local network protocol."""

from __future__ import annotations

from typing import Final

DEFAULT_PORT: Final = 6002
"""TCP port on which the kettle accepts its single local client."""

DISCOVERY_PORT: Final = 15103
"""UDP port used for broadcast discovery probes and replies."""

DEFAULT_TIMEOUT: Final = 10.0
"""Seconds allowed for connecting, sending and receiving one exchange."""

DEFAULT_HANDSHAKE_TIMEOUT: Final = 20.0
"""Seconds allowed to open a persistent session and receive its first frame."""

MAX_KETTLE_NAME_BYTES: Final = 32
"""Owner-selected UTF-8 name limit, not a measured firmware maximum."""

FRAME_PREFIX: Final = b"##00"
FRAME_SUFFIX: Final = b"&&"

APP_CMD_ACROSS: Final = "62"
"""JSON ``app_cmd`` value carrying a binary command in ``data2``."""

DISCOVERY_PROBE_PREFIX: Final = "Probe#"
DISCOVERY_PROBE_SUFFIX: Final = "-1"
DISCOVERY_PROBE_TIME_FORMAT: Final = "%Y-%m-%d-%H-%M-%S"

KEEP_CONNECT: Final = b"##000bKeepConnect&&"
"""Raw keep-alive frame sent first on every command connection."""

MIN_TARGET_TEMPERATURE_C: Final = 40
MAX_TARGET_TEMPERATURE_C: Final = 100
MIN_KEEP_WARM_MIN: Final = 0
MAX_KEEP_WARM_MIN: Final = 30
MIN_KEEP_WARM_TEMPERATURE_C: Final = 60
"""Accepted command ranges (SR-008), chosen conservatively by the owner."""
