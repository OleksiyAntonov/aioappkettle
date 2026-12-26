# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Asynchronous local client for one AppKettle kettle.

Standalone calls release their connection after each exchange. Connecting
explicitly keeps one session open for pushed status and serialised commands
(SR-005). Neither mode retries commands (SR-004).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
import logging
import re
import time
from typing import NamedTuple, Self

from .across import (
    ACK_OK,
    STATUS_CONTENT_LENGTH,
    STATUS_MIN_CONTENT_LENGTH,
    AcrossReply,
    Api,
    build_across,
    build_boil_content,
    parse_across,
    parse_device_info,
    parse_status,
)
from .const import (
    APP_CMD_ACROSS,
    DEFAULT_HANDSHAKE_TIMEOUT,
    DEFAULT_PORT,
    DEFAULT_TIMEOUT,
    FRAME_SUFFIX,
    KEEP_CONNECT,
    MAX_KEEP_WARM_MIN,
    MAX_KETTLE_NAME_BYTES,
    MAX_TARGET_TEMPERATURE_C,
    MIN_KEEP_WARM_MIN,
    MIN_KEEP_WARM_TEMPERATURE_C,
    MIN_TARGET_TEMPERATURE_C,
)
from .discovery import async_probe_host, parse_discovery_reply
from .exceptions import (
    AppKettleCommandRejectedError,
    AppKettleConnectionError,
    AppKettleError,
    AppKettleIdentityError,
    AppKettleProtocolError,
    AppKettleTimeoutError,
)
from .frame import decode_frame, encode_frame, split_frames
from .models import KettleDeviceInfo, KettleInfo, KettleState, KettleStatus, ProtocolEvent

_READ_CHUNK = 1024
_MAX_SERIAL = 0xFF
# Observed late API 36 replies arrived within about 32 s (OP-15); a later frame with
# the request serial is the kettle's own push counter, which cycles through
# all serials, so it no longer clears the possible late reply.
_LATE_STATUS_REPLY_WINDOW = 90.0
_ACTIVE_STATES = frozenset({KettleState.HEATING, KettleState.KEEP_WARM})
_HEATING_APIS = frozenset({Api.KETTLE_ON, Api.START_BOIL, Api.START_KEEP_WARM})
_LOGGER = logging.getLogger(__name__)
DEFAULT_PUSH_TIMEOUT = 45.0
_NAME_READ_BACK_DELAY = 1.0
# Head, length, reserved bytes, serial and API precede content that may hold
# the SSID or name; stuffing only lengthens the hex, so this prefix stays clear.
_ACROSS_HEADER_HEX_CHARS = 30
_HEX_TEXT = re.compile(r"[0-9A-Fa-f]*")


def validate_kettle_name(name: str) -> bytes:
    """Return validated UTF-8 bytes without changing the literal name (FR-LIB-019)."""
    if not isinstance(name, str) or not name or not name.isprintable() or name != name.strip():
        raise AppKettleCommandRejectedError(
            "Kettle name must be non-empty printable text without edge whitespace",
            api="SET_NAME",
            reason="invalid_kettle_name",
        )
    encoded = name.encode("utf-8")
    if len(encoded) > MAX_KETTLE_NAME_BYTES:
        raise AppKettleCommandRejectedError(
            f"Kettle name must occupy 1-{MAX_KETTLE_NAME_BYTES} UTF-8 bytes",
            api="SET_NAME",
            reason="invalid_kettle_name",
        )
    return encoded


def _require_not_off_base(status: KettleStatus) -> None:
    """Refuse heating when the kettle is reported off its base (FR-LIB-005)."""
    if status.on_base is False:
        raise AppKettleCommandRejectedError("Kettle is off its base")


def _validate_range(name: str, value: object, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise AppKettleCommandRejectedError(f"{name} must be an integer from {low} to {high}")
    return value


def _log_sent(api: Api, serial: int, content: bytes) -> None:
    if api is Api.SET_NAME:
        _LOGGER.debug("Sending API %s, serial %d, content redacted", api.value, serial)
    else:
        _LOGGER.debug("Sending API %s, serial %d, content %s", api.value, serial, content.hex())


def _log_received(reply: AcrossReply) -> None:
    # Status messages are already represented by the passive status callback.
    if reply.api in (Api.GET_DEVICE_INFO, Api.SET_NAME):
        _LOGGER.debug("Received API %s, serial %d, content redacted", reply.api, reply.serial)
    elif reply.api != Api.GET_STATUS:
        _LOGGER.debug(
            "Received API %s, serial %d, content %s", reply.api, reply.serial, reply.content.hex()
        )


def _warm_enough(status: KettleStatus) -> bool:
    return status.temperature_c is not None and status.temperature_c >= MIN_KEEP_WARM_TEMPERATURE_C


class _Session:
    """One open command connection; created only by ``AppKettleClient``."""

    def __init__(
        self,
        client: AppKettleClient,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        *,
        verify_identity: bool = True,
    ) -> None:
        self._client = client
        self._record_protocol = client._record_protocol  # noqa: SLF001
        self._reader = reader
        self._writer = writer
        self._buffer = b""
        self._pending: list[bytes] = []
        self._verify_identity = verify_identity
        self._allow_identityless_status_push = False
        self._ready = False
        self.reported_imei: str | None = None
        # Newest status received on this session, decoded once per frame in
        # receive order (FR-LIB-004).
        self.latest_status: KettleStatus | None = None
        # Serials of API 36 requests that may still receive a late reply (a
        # timed-out read or one completed by a push with another serial),
        # mapped to the monotonic time the possible late reply was recorded.
        self._pending_status_serials: dict[int, float] = {}
        self._status_reply_conflicts = False

    @property
    def _status_reply_pending(self) -> bool:
        return bool(self._pending_status_serials)

    def _expect_late_status_reply(self, serial: int) -> None:
        self._pending_status_serials[serial] = time.monotonic()

    def _settle_late_status_reply(self, reply: AcrossReply, *, push_envelope: bool) -> None:
        """Clear a possible late status reply when its serial arrives in time (FR-LIB-009)."""
        expected_at = self._pending_status_serials.get(reply.serial)
        if expected_at is None:
            return
        age_s = round(time.monotonic() - expected_at, 3)
        if age_s > _LATE_STATUS_REPLY_WINDOW:
            self._record_protocol(
                "late_status_reply_ignored",
                serial=reply.serial,
                age_s=age_s,
                push_envelope=push_envelope,
            )
            return
        del self._pending_status_serials[reply.serial]
        self._record_protocol(
            "late_status_reply",
            serial=reply.serial,
            age_s=age_s,
            push_envelope=push_envelope,
            status_reply_pending=self._status_reply_pending,
        )

    def _check_identity(self, imei: object) -> None:
        """Remember the IMEI the kettle reports and reject another kettle (FR-LIB-011)."""
        if not isinstance(imei, str) or not imei:
            return
        self.reported_imei = imei
        if self._verify_identity and imei != self._client.imei:
            raise AppKettleIdentityError(imei)

    def _record_unexpected_status_length(self, content: bytes) -> int:
        """Record raw API 36 content only when its decoded length is unexpected."""
        status_length = len(content) - int(bool(content) and content[0] == ACK_OK)
        if not STATUS_MIN_CONTENT_LENGTH <= status_length <= STATUS_CONTENT_LENGTH:
            self._record_protocol(
                "malformed_status_length",
                content_bytes=len(content),
                status_bytes=status_length,
                content_hex=content.hex(),
            )
        return status_length

    def _process_frame(self, frame: bytes) -> tuple[AcrossReply, KettleStatus | None, bool] | None:
        """Decode one received frame; return ``None`` for a frame without a reply.

        Every identity-validated status frame updates the base position
        exactly once, in receive order, whichever caller consumes it; frames
        from another kettle never do (FR-LIB-004, FR-LIB-011).
        """
        if frame == KEEP_CONNECT:
            self._record_protocol("keep_connect_echo")
        try:
            payload = decode_frame(frame)
        except AppKettleProtocolError:
            if frame != KEEP_CONNECT:
                # The outer frame can carry the IMEI; record its size only.
                self._record_protocol("malformed_frame", layer="outer", frame_bytes=len(frame))
            _LOGGER.debug("Ignoring malformed kettle frame", exc_info=True)
            return None
        imei = payload.get("imei")
        self._check_identity(imei)
        data3 = payload.get("data3")
        if not isinstance(data3, str):
            return None
        try:
            reply = parse_across(data3)
        except AppKettleProtocolError as err:
            header = data3[:_ACROSS_HEADER_HEX_CHARS]
            self._record_protocol(
                "malformed_frame",
                layer="across",
                reason=str(err),
                across_chars=len(data3),
                # Non-hexadecimal text is not Across data and is never copied.
                across_header_hex=header if _HEX_TEXT.fullmatch(header) else None,
            )
            _LOGGER.debug("Ignoring malformed kettle frame", exc_info=True)
            return None
        push_envelope = payload.get("wifi_cmd") == "62" and "app_cmd" not in payload
        self._record_protocol(
            "frame_received",
            api=reply.api,
            serial=reply.serial,
            content_bytes=len(reply.content),
            acknowledgement=reply.content[0] if reply.content else None,
            push_envelope=push_envelope,
        )
        status = None
        discard_status = False
        identity_validated = imei == self._client.imei or (
            self._allow_identityless_status_push
            and self.reported_imei == self._client.imei
            and "imei" not in payload
            and push_envelope
        )
        if reply.api == Api.GET_STATUS:
            if not identity_validated:
                # The first Across frame still determines the handshake's identity.
                if self._ready:
                    _LOGGER.debug("Ignoring unattributed status reply")
                return None if self._ready else (reply, None, False)
            if self._status_reply_pending and not push_envelope:
                _LOGGER.debug("Discarding possible late status reply")
                if not self._status_reply_conflicts:
                    self._status_reply_conflicts = self._conflicts_with_heating_status(
                        reply.content
                    )
                self._settle_late_status_reply(reply, push_envelope=False)
                return None
            self._settle_late_status_reply(reply, push_envelope=push_envelope)
            status_length = self._record_unexpected_status_length(reply.content)
            discard_status = status_length > STATUS_CONTENT_LENGTH
            if not discard_status:
                status = self._client._parse_status(reply.content)  # noqa: SLF001
                self.latest_status = status
                self._record_protocol(
                    "status",
                    state=status.state.value,
                    state_code=status.state_code,
                    on_base=status.on_base,
                    temperature_c=status.temperature_c,
                    target_temperature_c=status.target_temperature_c,
                    water_level_raw=status.water_level_raw,
                    keep_warm_remaining_min=status.keep_warm_remaining_min,
                    keep_warm_remaining_s=status.keep_warm_remaining_s,
                )
        return None if discard_status else (reply, status, status is not None and push_envelope)

    def _conflicts_with_heating_status(self, content: bytes) -> bool:
        latest = self.latest_status
        if latest is None:
            return True
        try:
            candidate = parse_status(content, previous_on_base=latest.on_base)
        except AppKettleProtocolError:
            return True
        return (
            candidate.on_base is not latest.on_base
            or candidate.state is not latest.state
            or _warm_enough(candidate) != _warm_enough(latest)
        )

    async def _async_next_reply(self) -> tuple[AcrossReply, KettleStatus | None, bool]:
        """Return the next Across reply, its decoded status and whether it is a push."""
        while True:
            while self._pending:
                result = self._process_frame(self._pending.pop(0))
                if result is not None:
                    return result
            chunk = await self._reader.read(_READ_CHUNK)
            if not chunk:
                self._record_protocol("peer_closed")
                raise AppKettleConnectionError("Kettle closed the connection")
            self._queue_received_bytes(chunk)

    def _queue_received_bytes(self, chunk: bytes) -> None:
        self._buffer += chunk
        if len(self._buffer) > 65536:  # noqa: PLR2004
            raise AppKettleProtocolError("Kettle receive buffer exceeded its limit")
        if FRAME_SUFFIX in self._buffer:
            frames, self._buffer = split_frames(self._buffer)
            self._pending.extend(frames)

    async def _queue_reader_buffer(self) -> None:
        """Queue bytes already buffered by StreamReader without waiting for input."""
        while True:
            read_buffer = getattr(self._reader, "_buffer", None)
            if not isinstance(read_buffer, bytearray):
                raise AppKettleProtocolError("Unsupported asyncio stream reader buffer")
            buffered_bytes = min(len(read_buffer), _READ_CHUNK)
            if not buffered_bytes:
                break
            chunk = await self._reader.read(buffered_bytes)
            self._queue_received_bytes(chunk)

    async def newest_status(self) -> KettleStatus | None:
        """Apply complete frames already received and return the newest status."""
        await self._queue_reader_buffer()
        while self._pending:
            self._process_frame(self._pending.pop(0))
        return self.latest_status

    async def async_ready(self) -> None:
        """Send ``KeepConnect`` and wait for the first Across frame.

        ``KeepConnect`` carries no IMEI, so the IMEI in the kettle's answer is
        its own, never an echo. A verifying session refuses a kettle that does
        not identify itself as the configured one (FR-LIB-011, SR-013).
        """
        self._writer.write(KEEP_CONNECT)
        await self._writer.drain()
        self._record_protocol("keep_connect_sent")
        await self._async_next_reply()
        if self._verify_identity and self.reported_imei is None:
            raise AppKettleIdentityError(None)
        self._ready = True
        self._record_protocol("session_ready")

    async def async_request(self, api: Api, content: bytes = b"") -> AcrossReply:
        """Send one request and return its reply; a command NACK raises."""
        return (await self._async_exchange(api, content))[0]

    def _check_heating_status(self, api: Api) -> None:
        if api in _HEATING_APIS and self._status_reply_conflicts:
            raise AppKettleCommandRejectedError(
                "Conflicting kettle status; heating command not sent",
                api=api.name,
                reason="conflicting_status",
            )

    async def _async_send(
        self, api: Api, content: bytes = b"", *, serial: int | None = None
    ) -> int:
        """Send an Across request and return its serial."""
        if serial is None:
            serial = self._client.next_serial()
        payload = {
            "app_cmd": APP_CMD_ACROSS,
            "imei": self._client.imei,
            "SubDev": "",
            "data2": build_across(api, serial, content),
        }
        _log_sent(api, serial, content)
        self._writer.write(encode_frame(payload))
        await self._writer.drain()
        self._record_protocol("request_sent", api=api.value, serial=serial)
        return serial

    async def async_request_status(self) -> KettleStatus:
        """Request API 36 and return the status decoded from its reply."""
        status = (await self._async_exchange(Api.GET_STATUS))[1]
        if status is None:  # pragma: no cover - verified sessions always decode
            raise AppKettleProtocolError("Kettle status reply could not be attributed")
        return status

    async def _async_exchange(
        self, api: Api, content: bytes = b""
    ) -> tuple[AcrossReply, KettleStatus | None]:
        self._check_heating_status(api)
        serial = await self._async_send(api, content)
        while True:
            reply, status, is_push = await self._async_next_reply()
            _log_received(reply)
            if reply.api != api.value or (api is Api.SET_NAME and reply.serial != serial):
                continue
            if api is Api.GET_STATUS and is_push and reply.serial != serial:
                self._expect_late_status_reply(serial)
            if api is not Api.GET_STATUS and not reply.accepted:
                self._record_protocol("request_rejected", api=api.value)
                rejection = AppKettleCommandRejectedError(
                    f"Kettle rejected command {api.name}",
                    api=api.name,
                    reply_content=reply.content,
                )
                try:
                    await self.newest_status()
                except AppKettleProtocolError as err:
                    raise rejection from err
                raise rejection
            await self.newest_status()
            return reply, status


class _ReplyWaiter(NamedTuple):
    api: Api
    serial: int
    future: asyncio.Future[tuple[AcrossReply, KettleStatus | None]]
    sender: asyncio.Task[object] | None
    initial_cancellations: int

    def cancellation_requested(self) -> bool:
        return self.future.cancelled() or (
            self.sender is not None and self.sender.cancelling() > self.initial_cancellations
        )


class _PushSession(_Session):
    """Single reader dispatching push status independently of command replies."""

    def __init__(
        self,
        client: AppKettleClient,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        on_status: Callable[[KettleStatus], None],
        on_disconnect: Callable[[AppKettleError], None],
    ) -> None:
        super().__init__(client, reader, writer)
        self._allow_identityless_status_push = True
        self.on_status = on_status
        self.on_disconnect = on_disconnect
        self._waiter: _ReplyWaiter | None = None
        self._task: asyncio.Task[None] | None = None
        self._failure: AppKettleError | None = None
        self._status_probe_succeeded = False
        self._probe_finished = asyncio.Event()
        self._probe_finished.set()
        self._push_deadline: float
        # Commands sent on this session whose reply did not arrive in time. A
        # late reply for one of them is discarded; the same command is never
        # sent again on this session, because the kettle's reply serials do
        # not identify the request (FR-LIB-009, SR-004).
        self.unanswered: set[str] = set()

    @property
    def connected(self) -> bool:
        return self._task is not None and not self._task.done() and self._failure is None

    def start(self) -> None:
        self._set_push_deadline()
        self._task = asyncio.create_task(self._async_listen())

    def _set_push_deadline(self) -> None:
        self._push_deadline = asyncio.get_running_loop().time() + self._client.push_timeout

    def _publish_status(self, status: KettleStatus | None, *, is_push: bool) -> None:
        if status is not None:
            if is_push:
                self._set_push_deadline()
                self._status_probe_succeeded = False
            self.on_status(status)

    def _process_frame(self, frame: bytes) -> tuple[AcrossReply, KettleStatus | None, bool] | None:
        waiter = self._waiter
        if waiter is not None and waiter.api is Api.GET_STATUS and waiter.cancellation_requested():
            # A cancelled drain may leave the reply future pending until sender cleanup.
            self._expect_late_status_reply(waiter.serial)
        return super()._process_frame(frame)

    async def _async_listen(self) -> None:
        try:
            while True:
                try:
                    async with asyncio.timeout_at(self._push_deadline):
                        reply, status, is_push = await self._async_next_reply()
                except TimeoutError:
                    self._record_protocol("status_timeout", timeout_s=self._client.push_timeout)
                    if self._status_probe_succeeded:
                        self._record_protocol("status_probe_grace_expired")
                        raise AppKettleTimeoutError(
                            "No pushed status after the read-only status probe"
                        ) from None
                    await self._async_probe_after_silence()
                    continue
                _log_received(reply)
                self._publish_status(status, is_push=is_push)
                if reply.api in self.unanswered:
                    self.unanswered.discard(reply.api)
                    _LOGGER.debug("Discarding late reply to API %s", reply.api)
                    continue
                waiter = self._waiter
                if (
                    waiter is not None
                    and reply.api == waiter.api
                    and (waiter.api is not Api.SET_NAME or reply.serial == waiter.serial)
                    and not waiter.future.done()
                ):
                    if waiter.api is Api.GET_STATUS and is_push and reply.serial != waiter.serial:
                        self._expect_late_status_reply(waiter.serial)
                    await self._deliver_waiter_reply(reply, status, waiter.future)
        except TimeoutError:
            self._record_protocol("status_timeout", timeout_s=self._client.push_timeout)
            self.fail(AppKettleTimeoutError("No kettle status within the push timeout"))
        except OSError as err:
            self.fail(AppKettleConnectionError(f"Kettle connection lost: {err}"))
        except AppKettleError as err:
            self.fail(err)
        finally:
            self._writer.close()

    async def wait_for_probe(self) -> None:
        """Wait for the reader's bounded probe before choosing a command session."""
        await self._probe_finished.wait()

    def requires_reconnect(self, apis: set[str]) -> bool:
        return bool(apis & self.unanswered) or (
            self._status_reply_pending and Api.GET_STATUS.value in apis
        )

    async def _async_probe_after_silence(self) -> None:
        self.latest_status = None
        if self._waiter is not None or self.unanswered or self._status_reply_pending:
            self._record_protocol(
                "status_probe_skipped",
                request_waiting=self._waiter is not None,
                unanswered_apis=",".join(sorted(self.unanswered)),
                status_reply_pending=self._status_reply_pending,
            )
            raise AppKettleTimeoutError("No status while a request is pending")
        # The reader must not wait on the client lock: an operation may hold
        # it while doing UDP I/O or waiting for the reader to dispatch a reply.
        self._probe_finished.clear()
        probe_timeout = self._client.timeout
        try:
            async with asyncio.timeout(probe_timeout):
                await self._async_probe_status()
        except TimeoutError as err:
            self._record_protocol("status_probe_timeout", timeout_s=probe_timeout)
            raise AppKettleTimeoutError("Read-only status probe timed out") from err
        finally:
            self._probe_finished.set()

    async def _async_probe_status(self) -> None:
        """Resume on a confirmed push; otherwise grant one grace interval."""
        serial = await self._async_send(Api.GET_STATUS)
        self._record_protocol("status_probe_sent", api=Api.GET_STATUS.value, serial=serial)
        while True:
            reply, status, is_push = await self._async_next_reply()
            _log_received(reply)
            if status is None:
                continue
            if is_push and reply.serial != serial:
                self._expect_late_status_reply(serial)
            if not is_push:
                self._set_push_deadline()
            self._publish_status(status, is_push=is_push)
            self._status_probe_succeeded = True
            self._record_protocol(
                "status_probe_completed", result="push_resumed" if is_push else "reply"
            )
            return

    async def _deliver_waiter_reply(
        self,
        reply: AcrossReply,
        status: KettleStatus | None,
        future: asyncio.Future[tuple[AcrossReply, KettleStatus | None]],
    ) -> None:
        result = (reply, status)
        # Let separately delivered transport callbacks reach the single reader
        # before waking command preconditions.
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        try:
            if not future.done():
                await self._drain_buffered_replies()
        except AppKettleProtocolError:
            if (
                self._waiter is not None
                and self._waiter.future is future
                and self._waiter.api is not Api.GET_STATUS
                and not reply.accepted
                and not future.done()
            ):
                future.set_result(result)
            raise
        if not future.done():
            future.set_result(result)

    def fail(self, error: AppKettleError) -> None:
        """Invalidate the session before a late ACK can satisfy another command."""
        if self._failure is not None:
            return
        _LOGGER.debug("Kettle session invalidated: %s", error)
        self._failure = error
        self._record_protocol("session_failed", error_type=type(error).__name__)
        self._writer.close()
        if self._task is not None and asyncio.current_task() is not self._task:
            self._task.cancel()
        if self._waiter is not None and not self._waiter.future.done():
            self._waiter.future.set_exception(error)
        self.on_disconnect(error)

    async def close(self) -> None:
        """Cancel the reader and release the socket without reconnecting."""
        self._record_protocol("session_closed")
        if self._task is not None:
            self._task.cancel()
        self._writer.close()
        if self._task is not None:
            # Wait for the cancelled reader without swallowing caller cancellation.
            await asyncio.wait((self._task,))
            if not self._task.cancelled():
                self._task.result()
        try:
            await self._writer.wait_closed()
        except OSError:
            _LOGGER.debug("Error closing kettle connection", exc_info=True)

    async def newest_status(self) -> KettleStatus | None:
        # Only the listener consumes frames; it applies buffered frames before
        # the waiting command resumes.
        return self.latest_status

    async def _drain_buffered_replies(self) -> None:
        await self._queue_reader_buffer()
        while self._pending:
            result = self._process_frame(self._pending.pop(0))
            if result is None:
                continue
            reply, status, is_push = result
            _log_received(reply)
            self._publish_status(status, is_push=is_push)
            if reply.api in self.unanswered:
                self.unanswered.discard(reply.api)

    async def _async_exchange(
        self, api: Api, content: bytes = b""
    ) -> tuple[AcrossReply, KettleStatus | None]:
        await self._probe_finished.wait()
        if not self.connected:
            raise self._failure or AppKettleConnectionError("Kettle is disconnected")
        if self.requires_reconnect({api.value}):
            # Callers reconnect before resending such a command; never let a
            # late reply confirm it.
            error = AppKettleConnectionError(f"Earlier {api.name} request is unanswered")
            self.fail(error)
            raise error
        self._check_heating_status(api)
        future: asyncio.Future[tuple[AcrossReply, KettleStatus | None]] = (
            asyncio.get_running_loop().create_future()
        )
        serial = self._client.next_serial()
        sender = asyncio.current_task()
        self._waiter = _ReplyWaiter(
            api, serial, future, sender, sender.cancelling() if sender is not None else 0
        )
        try:
            await self._async_send(api, content, serial=serial)
            reply, status = await future
            if api is not Api.GET_STATUS and not reply.accepted:
                self._record_protocol("request_rejected", api=api.value)
                raise AppKettleCommandRejectedError(
                    f"Kettle rejected command {api.name}",
                    api=api.name,
                    reply_content=reply.content,
                )
            return reply, status
        finally:
            if future.done() and not future.cancelled():
                future.exception()
            else:
                future.cancel()
                if api is Api.GET_STATUS:
                    self._expect_late_status_reply(serial)
                else:
                    self.unanswered.add(api.value)
            self._waiter = None


class AppKettleClient:
    """Client for a single kettle identified by host and IMEI."""

    def __init__(
        self,
        host: str,
        imei: str,
        *,
        port: int = DEFAULT_PORT,
        timeout: float = DEFAULT_TIMEOUT,
        push_timeout: float = DEFAULT_PUSH_TIMEOUT,
        handshake_timeout: float = DEFAULT_HANDSHAKE_TIMEOUT,
        on_base: bool | None = None,
    ) -> None:
        """Initialise the client without opening a connection.

        ``on_base`` seeds the confirmed base position used for standby (code 2)
        until a status establishes it (FR-LIB-004). Only pass a position the
        caller confirmed shortly before, for example across a restart that is
        shorter than the base's standby delay; ``None`` keeps it unknown.
        ``handshake_timeout`` bounds opening a persistent session until its
        first frame; standalone exchanges use ``timeout`` (FR-LIB-002).
        """
        if not imei:
            raise ValueError("imei must not be empty")
        self.host = host
        self.imei = imei
        self.port = port
        self.timeout = timeout
        self.push_timeout = push_timeout
        self.handshake_timeout = handshake_timeout
        self._lock = asyncio.Lock()
        self._serial = 0
        self._push_session: _PushSession | None = None
        self._replacing_push = False
        self._persistent = False
        self._connection_time = 0.0
        self._remote_address: str | None = None
        self._protocol_queue: asyncio.Queue[ProtocolEvent] | None = None
        self._protocol_session = 0
        self._on_base: bool | None = on_base

    def _parse_status(self, content: bytes) -> KettleStatus:
        """Decode status while retaining confirmed base position across standby."""
        status = parse_status(content, previous_on_base=self._on_base)
        if status.on_base is not None:
            self._on_base = status.on_base
        return status

    def set_protocol_queue(self, queue: asyncio.Queue[ProtocolEvent] | None) -> None:
        """Attach/detach a non-blocking event queue without changing kettle traffic.

        A full queue replaces its oldest event and the incoming event with
        an explicit two-event loss marker. Consumers must treat such a
        capture as incomplete. The library never performs file I/O.
        """
        self._protocol_queue = queue

    def _record_protocol(self, event: str, **data: str | int | float | bool | None) -> None:
        queue = self._protocol_queue
        if queue is None:
            return
        record = ProtocolEvent(
            event=event,
            time=datetime.now(UTC).isoformat(timespec="milliseconds"),
            monotonic_s=time.monotonic(),
            session=self._protocol_session,
            data=data,
        )
        try:
            queue.put_nowait(record)
        except asyncio.QueueFull:
            queue.get_nowait()
            queue.task_done()
            queue.put_nowait(
                ProtocolEvent(
                    event="events_lost",
                    time=record.time,
                    monotonic_s=record.monotonic_s,
                    session=record.session,
                    data={"count": 2},
                )
            )
            _LOGGER.exception("Protocol diagnostic queue overflow; capture is incomplete")

    async def __aenter__(self) -> Self:
        """Return the client; call ``async_connect`` to enable push."""
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        """Release a persistent session, if opened."""
        await self.async_disconnect()

    @property
    def connected(self) -> bool:
        """Return whether the persistent session is alive and receiving status."""
        return self._push_session is not None and self._push_session.connected

    @property
    def remote_address(self) -> str | None:
        """Return the IP address of the last persistent session, or ``None``.

        ``host`` may be a DNS name that is resolved on every connection
        (FR-LIB-010); this is the address it resolved to.
        """
        return self._remote_address

    async def async_connect(
        self,
        on_status: Callable[[KettleStatus], None],
        on_disconnect: Callable[[AppKettleError], None],
    ) -> float:
        """Open a persistent read-only session; return TCP connection time.

        Repeated calls reuse the session. Reconnection is explicit and never
        replays a command (FR-LIB-009, SR-004).
        """
        async with self._lock:
            self._persistent = True
            if self.connected:
                return self._connection_time
            await self._async_open_push(on_status, on_disconnect)
            return self._connection_time

    async def _async_open_push(
        self,
        on_status: Callable[[KettleStatus], None],
        on_disconnect: Callable[[AppKettleError], None],
    ) -> None:
        """Replace the persistent session with a new one; the lock must be held."""
        await self._async_close_push()
        self._protocol_session += 1
        self._record_protocol("connection_attempt", handshake_timeout_s=self.handshake_timeout)
        try:
            async with asyncio.timeout(self.handshake_timeout):
                started = time.monotonic()
                reader, writer = await asyncio.open_connection(self.host, self.port)
                self._connection_time = time.monotonic() - started
                self._record_protocol("tcp_connected", connection_time_s=self._connection_time)
                peer = writer.get_extra_info("peername")
                if isinstance(peer, tuple) and peer:
                    self._remote_address = str(peer[0])
                session = _PushSession(self, reader, writer, on_status, on_disconnect)
                self._push_session = session
                await session.async_ready()
                session.start()
        except (TimeoutError, OSError, AppKettleError) as err:
            self._record_protocol("connection_failed", error_type=type(err).__name__)
            await self._async_close_push()
            if isinstance(err, TimeoutError):
                raise AppKettleTimeoutError(f"No answer from {self.host}") from err
            if isinstance(err, OSError):
                raise AppKettleConnectionError(f"Cannot reach {self.host}: {err}") from err
            raise
        except asyncio.CancelledError:
            await self._async_close_push()
            raise

    async def _async_close_push(self) -> None:
        push, self._push_session = self._push_session, None
        if push is not None:
            await push.close()

    async def async_disconnect(self) -> None:
        """Release the session; subsequent standalone calls use short exchanges."""
        async with self._lock:
            await self._async_close_push()
            self._persistent = False

    def next_serial(self) -> int:
        """Return the next Across serial number (1 to 255, wrapping)."""
        self._serial = self._serial % _MAX_SERIAL + 1
        return self._serial

    async def _async_prepare_push(
        self, push: _PushSession, codes: set[str], deadline: asyncio.Timeout
    ) -> None:
        await push.wait_for_probe()
        if not push.connected:
            # The queued operation was never sent, so a reconnect is not a retry.
            _LOGGER.debug("Kettle session closed while a command was queued; reconnecting")
        elif push.requires_reconnect(codes):
            _LOGGER.debug("Possible late reply; reconnecting before sending request")
            if codes & push.unanswered:
                push.fail(AppKettleTimeoutError("Kettle request timed out"))
        else:
            return
        self._replacing_push = True
        try:
            await self._async_open_push(push.on_status, push.on_disconnect)
        except asyncio.CancelledError:
            if deadline.expired():
                push.fail(AppKettleTimeoutError("Kettle session replacement timed out"))
            else:
                push.fail(AppKettleConnectionError("Kettle session replacement cancelled"))
            raise
        except AppKettleError as err:
            push.fail(err)
            raise
        finally:
            self._replacing_push = False

    @asynccontextmanager
    async def _async_session(self, commands: Iterable[Api] = ()) -> AsyncIterator[_Session]:
        """Open one connection, wait until the kettle is ready and close it.

        ``commands`` lists the commands the caller may send in this session.
        After acquiring the lock, session preparation and all requests share
        one client timeout. Nothing is retried (SR-004).

        On a persistent session that still receives status, a request without
        a reply in time raises :class:`AppKettleTimeoutError` but keeps the
        session, so that a following command such as Stop is sent at once
        (SR-003). The unanswered command is remembered: its late reply is
        discarded, and sending it again uses a new session (FR-LIB-009).
        """
        may_recover_session = self.connected or self._replacing_push
        codes = {api.value for api in commands}
        async with self._lock:
            active_push = None
            try:
                async with asyncio.timeout(self.timeout) as deadline:
                    if self._persistent:
                        active_push = self._push_session
                        if active_push is not None and (
                            active_push.connected or may_recover_session
                        ):
                            await self._async_prepare_push(active_push, codes, deadline)
                        active_push = self._push_session
                        if active_push is None:
                            raise AppKettleConnectionError("Kettle is disconnected")
                        yield active_push
                        return
                    reader, writer = await asyncio.open_connection(self.host, self.port)
                    try:
                        session = _Session(self, reader, writer)
                        await session.async_ready()
                        yield session
                    finally:
                        writer.close()
                        await writer.wait_closed()
            except TimeoutError as err:
                self._record_protocol("request_timeout", apis=",".join(sorted(codes)))
                if self._push_session is not None and not self._push_session.connected:
                    self._push_session.fail(AppKettleTimeoutError("Kettle request timed out"))
                raise AppKettleTimeoutError(f"No answer from {self.host}") from err
            except OSError as err:
                if self._push_session is not None:
                    self._push_session.fail(AppKettleConnectionError(str(err)))
                raise AppKettleConnectionError(f"Cannot reach {self.host}: {err}") from err
            except asyncio.CancelledError:
                if active_push is not None:
                    active_push.fail(AppKettleConnectionError("Kettle request cancelled"))
                raise

    async def _async_command(self, api: Api) -> None:
        async with self._async_session((api,)) as session:
            await session.async_request(api)

    async def async_check_connection(self) -> float:
        """Verify that the kettle accepts a TCP connection.

        The connection is closed immediately; no bytes are sent, so the
        check cannot change the appliance state (SR-002). An active persistent
        session reuses its connection timing instead of opening a competing
        socket. Returns the connection establishment time in seconds.
        """
        async with self._lock:
            if self.connected:
                return self._connection_time
            await self._async_close_push()
            try:
                async with asyncio.timeout(self.timeout):
                    started = time.monotonic()
                    _, writer = await asyncio.open_connection(self.host, self.port)
                    elapsed = time.monotonic() - started
                    writer.close()
                    await writer.wait_closed()
                    return elapsed
            except TimeoutError as err:
                raise AppKettleTimeoutError(f"No answer from {self.host}") from err
            except OSError as err:
                raise AppKettleConnectionError(f"Cannot reach {self.host}: {err}") from err

    async def async_read_imei(self) -> str:
        """Return the IMEI the kettle reports over TCP (FR-LIB-011).

        Works across routed network segments. Only ``KeepConnect`` is sent
        (SR-002). An active persistent session answers from its own frames
        instead of opening a competing socket (SR-005). Raises
        :class:`AppKettleConnectionError` if the kettle cannot be reached and
        :class:`AppKettleIdentityError` if it does not report an IMEI.
        """
        async with self._lock:
            push = self._push_session
            if push is not None and push.connected and push.reported_imei is not None:
                return push.reported_imei
            position = self._on_base
            try:
                async with asyncio.timeout(self.timeout):
                    reader, writer = await asyncio.open_connection(self.host, self.port)
                    session = _Session(self, reader, writer, verify_identity=False)
                    try:
                        await session.async_ready()
                        await session.newest_status()
                    finally:
                        # A probe that did not confirm this kettle's identity
                        # must not change the retained position (FR-LIB-004).
                        if session.reported_imei != self.imei:
                            self._on_base = position
                        writer.close()
                        with suppress(OSError):
                            await writer.wait_closed()
            except TimeoutError as err:
                raise AppKettleTimeoutError(f"No answer from {self.host}") from err
            except OSError as err:
                raise AppKettleConnectionError(f"Cannot reach {self.host}: {err}") from err
        if session.reported_imei is None:
            raise AppKettleIdentityError(None)
        return session.reported_imei

    async def async_get_info(self) -> KettleInfo:
        """Read identity and network details with a unicast discovery probe.

        Only the read-only discovery probe is sent (SR-012). Raises
        :class:`AppKettleTimeoutError` without a reply and
        :class:`AppKettleProtocolError` for a malformed reply or a reply that
        belongs to another kettle.
        """
        async with self._lock:
            return await self._async_probe_info()

    async def _async_probe_info(self) -> KettleInfo:
        """Read and identity-check discovery while the client lock is held."""
        reply = await async_probe_host(self.host, self.timeout)
        if reply is None:
            raise AppKettleTimeoutError(f"No discovery reply from {self.host}")
        info = parse_discovery_reply(reply)
        if info.imei != self.imei:
            raise AppKettleProtocolError("Discovery reply belongs to another kettle")
        return info

    async def async_set_name(self, name: str) -> KettleInfo:
        """Rename once and return exact verified discovery data (FR-LIB-019).

        The complete name occupies 1-32 UTF-8 bytes; no implicit ``AK_`` prefix
        or truncation is applied. A matching API/serial C8 and discovery
        read-back are required. Timeout does not prove the name was unchanged.
        """
        encoded = validate_kettle_name(name)
        async with self._async_session((Api.SET_NAME,)) as session:
            await session.async_request(Api.SET_NAME, bytes([4, len(encoded)]) + encoded)
            # Match the settling interval of the owner-verified diagnostic procedure.
            await asyncio.sleep(_NAME_READ_BACK_DELAY)
            info = await self._async_probe_info()
            if info.name != name:
                raise AppKettleProtocolError("Kettle name read-back does not match the request")
            return info

    async def async_get_status(self) -> KettleStatus:
        """Read the current kettle status (API 36)."""
        async with self._async_session((Api.GET_STATUS,)) as session:
            return await session.async_request_status()

    async def async_get_device_info_raw(self) -> bytes:
        """Read API 33's uninterpreted reply content, including its acknowledgement.

        The contents may include private identifiers and network information.
        No field meanings or units are inferred (FR-LIB-017).
        """
        async with self._async_session((Api.GET_DEVICE_INFO,)) as session:
            reply = await session.async_request(Api.GET_DEVICE_INFO)
        return reply.content

    async def async_get_device_info(self) -> KettleDeviceInfo:
        """Read the observed Wi-Fi name and MCU version via API 33 (FR-LIB-017)."""
        return parse_device_info(await self.async_get_device_info_raw())

    def _has_live_push_status(self) -> bool:
        """Return whether a live push session already holds the kettle status.

        Reading API 36 again would force a new connection whenever an earlier
        status read may still be answered late, and a sleeping base can miss
        that replacement deadline.
        """
        push = self._push_session
        return (
            self._persistent
            and push is not None
            and push.connected
            and push.latest_status is not None
        )

    async def async_boil(self, target_temperature_c: int, keep_warm_min: int = 0) -> None:
        """Start heating after an explicit user request (SR-001).

        The ranges are checked before any connection is opened (SR-008). One
        session reads the status and refuses only an explicit off-base
        position; an unknown position does not block the request, because the
        kettle's own protections refuse heating without a seated jug. If not
        heating or keeping warm, the kettle is woken (API 41) first and the
        off-base check is repeated. If the kettle rejects API 39, it is woken
        once more and API 39 is sent one more time (FR-LIB-005); a rejection
        means the command was not executed, so this cannot double a boil
        (SR-004). Timeouts and local refusals are never retried. Conflicting
        status on the same connection prevents wake or heating. A live
        persistent session uses its newest pushed status instead of reading
        API 36, so a possible late status reply does not force a new
        connection; otherwise the status is read first.
        """
        target = _validate_range(
            "target_temperature_c",
            target_temperature_c,
            MIN_TARGET_TEMPERATURE_C,
            MAX_TARGET_TEMPERATURE_C,
        )
        keep_warm = _validate_range(
            "keep_warm_min", keep_warm_min, MIN_KEEP_WARM_MIN, MAX_KEEP_WARM_MIN
        )
        content = build_boil_content(target, keep_warm)
        use_pushed = self._has_live_push_status()
        commands: tuple[Api, ...] = (Api.KETTLE_ON, Api.START_BOIL)
        if not use_pushed:
            commands = (Api.GET_STATUS, *commands)
        async with self._async_session(commands) as session:
            status: KettleStatus | None
            if use_pushed:
                status = await session.newest_status()
            else:
                replied = await session.async_request_status()
                # A status pushed after the reply is newer than the reply itself.
                status = await session.newest_status() or replied
            if status is not None:
                _require_not_off_base(status)
            # Without a status (dropped meanwhile), wake as for an unknown state.
            if status is None or status.state not in _ACTIVE_STATES:
                status = await self._async_wake_for_boil(session, status)
            try:
                await session.async_request(Api.START_BOIL, content)
            except AppKettleCommandRejectedError as err:
                if err.reply_content is None:
                    raise
                _LOGGER.debug("Kettle rejected START_BOIL; waking and retrying once")
                self._record_protocol("boil_retry", api=Api.START_BOIL.value)
                await self._async_wake_for_boil(session, await session.newest_status() or status)
                await session.async_request(Api.START_BOIL, content)

    async def _async_wake_for_boil(
        self, session: _Session, status: KettleStatus | None
    ) -> KettleStatus | None:
        """Send API 41 and refuse heating if the kettle is now reported off base."""
        if status is not None:
            _require_not_off_base(status)
        await session.async_request(Api.KETTLE_ON)
        # The kettle may have been lifted while the wake was answered.
        woken = await session.newest_status() or status
        if woken is not None:
            _require_not_off_base(woken)
        return woken

    async def async_stop(self) -> None:
        """Stop heating or keep-warm (API 3A); always permitted (SR-003)."""
        await self._async_command(Api.STOP_BOIL)

    async def async_keep_warm_start(self, keep_warm_min: int) -> None:
        """Check status and start keep-warm (API 4A), without wake or fallback.

        As for boil, a live persistent session checks its newest pushed status
        instead of reading API 36, so a possible late status reply does not
        force a new connection; otherwise, or when a replacement session has
        no status yet, the status is read first.
        """
        duration = _validate_range("keep_warm_min", keep_warm_min, 1, MAX_KEEP_WARM_MIN)
        use_pushed = self._has_live_push_status()
        commands: tuple[Api, ...] = (Api.START_KEEP_WARM,)
        if not use_pushed:
            commands = (Api.GET_STATUS, *commands)
        async with self._async_session(commands) as session:
            status = await session.newest_status()
            if status is None:
                # A replacement session may receive a fresh push during setup.
                replied = await session.async_request_status()
                status = await session.newest_status() or replied
            if status.state is KettleState.STANDBY:
                raise AppKettleCommandRejectedError(
                    "Keep-warm is unavailable in standby",
                    api="START_KEEP_WARM",
                    reason="keep_warm_standby",
                )
            if not _warm_enough(status):
                raise AppKettleCommandRejectedError(
                    "Keep-warm requires a known temperature of at least 60 °C",
                    api="START_KEEP_WARM",
                    reason="keep_warm_temperature_required",
                )
            await session.async_request(Api.START_KEEP_WARM, bytes([duration]))

    async def async_standby(self) -> None:
        """Put the kettle into standby (API 42)."""
        await self._async_command(Api.STANDBY)
