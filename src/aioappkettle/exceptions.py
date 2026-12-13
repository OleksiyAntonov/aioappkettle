# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Exceptions raised by aioappkettle."""

from __future__ import annotations


class AppKettleError(Exception):
    """Base class for all aioappkettle errors."""


class AppKettleConnectionError(AppKettleError):
    """The kettle could not be reached or the connection was lost."""


class AppKettleTimeoutError(AppKettleConnectionError):
    """The kettle did not answer within the configured timeout."""


class AppKettleProtocolError(AppKettleError):
    """The kettle sent data that does not match the expected protocol."""


class AppKettleIdentityError(AppKettleProtocolError):
    """The device did not identify itself as the configured kettle.

    ``reported`` is the IMEI the device reported, or ``None`` if it reported none.
    """

    def __init__(self, reported: str | None) -> None:
        """Store the reported IMEI."""
        self.reported = reported
        super().__init__(
            "Kettle did not report its IMEI"
            if reported is None
            else "Device reports another IMEI than the configured kettle"
        )


class AppKettleCommandRejectedError(AppKettleError):
    """A command was refused by a safety check or by the kettle."""

    def __init__(
        self,
        message: str,
        *,
        api: str | None = None,
        reply_content: bytes | None = None,
        reason: str | None = None,
    ) -> None:
        """Store protocol details or the machine-readable local rejection reason."""
        self.api = api
        self.reply_content = reply_content
        self.reason = reason
        super().__init__(message)


class AppKettleNotSupportedError(AppKettleError):
    """The requested operation is not implemented by this library version."""
