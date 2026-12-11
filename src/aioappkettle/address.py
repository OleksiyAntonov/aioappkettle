# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Validation of the kettle address (FR-LIB-010)."""

from __future__ import annotations

import ipaddress
import re

_MAX_HOSTNAME_LENGTH = 253
_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")


def normalize_host(host: str) -> str:
    """Return a normalised IPv4 address or DNS host name; raise ``ValueError``.

    Host names are not resolved here: they are resolved on every connection
    and probe, so a changed DNS record applies at the next connection. IPv6 is
    rejected because discovery is IPv4 only.
    """
    value = host.strip().lower().removesuffix(".")
    if not value or len(value) > _MAX_HOSTNAME_LENGTH:
        raise ValueError("host must be an IPv4 address or a DNS host name")
    labels = value.split(".")
    if all(label.isdigit() for label in labels):
        try:
            return str(ipaddress.IPv4Address(value))
        except ValueError as err:
            raise ValueError("host is not a valid IPv4 address") from err
    if not all(_LABEL.match(label) for label in labels):
        raise ValueError("host must be an IPv4 address or a DNS host name")
    return value
