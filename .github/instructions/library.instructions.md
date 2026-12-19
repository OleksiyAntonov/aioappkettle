---
applyTo: "src/aioappkettle/**"
---
<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# aioappkettle library rules

- No framework imports or dependencies. Pure asyncio with the standard library only,
  unless a new dependency is approved and recorded in `docs/design.md`.
- At most one TCP connection per client. An explicitly connected client keeps
  one reader for pushed status and API-matched replies, with commands serialised
  by the client lock. After 45 seconds without a push, issue one read-only
  API 36 probe with a single timeout covering send and receive. A valid
  status response grants one more 45-second push grace period. Only a
  confirmed push (`wifi_cmd` 62 without `app_cmd`) resets the push deadline
  and normally restores the probe budget, including when drained behind a
  command reply. A pushed API 36 frame with the active request's serial
  completes that read without leaving a possible late status reply pending. A
  mismatched pushed API 36 frame that completes a read or probe, or a timed-out
  read, remains quarantined: discard subsequent non-push API 36 frames and
  reconnect before the next explicit API 36 exchange, including queued
  requests. A completed probe grants one push grace interval; do not probe
  again on that connection. Quarantine
  starts before decoding if the API 36 reply future or sending task has
  been cancelled, even during a blocked send. Caller cancellation while
  waiting for a probe invalidates the session; a caller deadline alone
  does not cancel the independently bounded probe.
  Unattributed status cannot satisfy an exchange. Quarantined replies
  never update status but veto pending wake or heating writes if they
  conflict with the heating preconditions. Stop remains available.
  Notify the owner once if replacement fails or is cancelled. The reader
  does not acquire the client lock; only pending TCP replies prevent
  probing, and new TCP exchanges wait for a running probe. An operation
  queued during replacement may reconnect before its first send if the new
  session dies after its handshake. Do not reconnect implicitly for calls
  started after disconnection. Release
  the reader/socket on disconnect. Standalone calls still release their
  connection after each exchange. Reconnection must never replay commands
  (FR-LIB-009, NFR-PERF-001, SR-004, SR-005, SR-012).
- Map failures to the `AppKettleError` hierarchy; never leak raw `OSError`
  or `TimeoutError`.
- Unverified protocol layers raise `AppKettleNotSupportedError` (SR-002).
- Models are frozen dataclasses; unknown values are `None`, never a guessed
  default (SR-006).
