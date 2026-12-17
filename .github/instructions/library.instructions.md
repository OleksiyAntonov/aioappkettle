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
  by the client lock. After 45 seconds without status, issue one bounded,
  read-only API 36 probe. A matching status reply grants one more 45-second
  push grace period; do not probe again until a pushed status resumes. Release
  the reader/socket on disconnect. Standalone calls still release their
  connection after each exchange. Reconnection must never replay commands
  (FR-LIB-009, NFR-PERF-001, SR-004, SR-005, SR-012).
- Map failures to the `AppKettleError` hierarchy; never leak raw `OSError`
  or `TimeoutError`.
- Unverified protocol layers raise `AppKettleNotSupportedError` (SR-002).
- Models are frozen dataclasses; unknown values are `None`, never a guessed
  default (SR-006).
