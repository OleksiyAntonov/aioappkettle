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
  by the client lock. Standalone calls still release their connection after
  each exchange. Release the reader/socket on disconnect; expire silent push
  sessions after 45 seconds. Reconnection must never replay commands
  (FR-LIB-009, NFR-PERF-001, SR-004, SR-005).
- Map failures to the `AppKettleError` hierarchy; never leak raw `OSError`
  or `TimeoutError`.
- Unverified protocol layers raise `AppKettleNotSupportedError` (SR-002).
- Models are frozen dataclasses; unknown values are `None`, never a guessed
  default (SR-006).
