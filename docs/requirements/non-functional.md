<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Non-functional requirements

| Item | Value |
| --- | --- |
| Document | Quality requirements |
| Product | `aioappkettle` library |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| ID prefixes | `NFR-PERF` |
| Related | [Requirements overview](index.md), [Design](../design.md) |

Repository quality rules (lint, coverage, licensing, documentation) are
enforced by `make check` and CI; they implement the system requirements
NFR-MNT, NFR-LEG and NFR-DOC and are not repeated here.

## Performance

| ID | Requirement | Prio | Verif. | Status | Source | Owner |
| --- | --- | --- | --- | --- | --- | --- |
| NFR-PERF-002 | Connection handshakes and request sequences shall default to a 10 s timeout; a persistent reader shall default to 45 s without valid status before expiring. Both timeouts shall be configurable. | Must | T | Verified | STK-001, STK-003 | Library |

## Traceability

| Requirement | Design element | Verification |
| --- | --- | --- |
| NFR-PERF-002 | `DEFAULT_TIMEOUT`, `DEFAULT_PUSH_TIMEOUT` | `tests/test_client.py::test_persistent_command_timeout_keeps_session`, `tests/test_client.py::test_persistent_silence_times_out` |
