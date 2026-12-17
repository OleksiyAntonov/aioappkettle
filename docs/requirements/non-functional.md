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

| ID | Requirement | Prio | Verif. | Status | Source |
| --- | --- | --- | --- | --- | --- |
| NFR-PERF-002 | Connection handshakes, request sequences and a single read-only status probe shall default to a 10 s timeout covering send and receive. Once a request sequence acquires the client lock, any wait for an in-progress probe, any connection preparation or replacement, and all requests in the sequence shall share that deadline. Expiry while waiting for the probe shall not cancel the independently bounded probe. A persistent reader shall default to a 45 s push deadline and, after a successful probe without a confirmed push, one additional 45 s push grace period. Both timeouts shall be configurable. | High | T | Implemented [live probe timing pending] | STK-001, STK-003 |

## Traceability

| Requirement | Design element | Verification |
| --- | --- | --- |
| NFR-PERF-002 | `DEFAULT_TIMEOUT`, `DEFAULT_PUSH_TIMEOUT`, `AppKettleClient._async_session` | `tests/test_client.py::test_persistent_command_timeout_keeps_session`, `tests/test_client.py::test_persistent_silence_times_out`, `tests/test_client.py::test_persistent_silence_probe_restores_status_and_command_access`, `tests/test_client.py::test_probe_status_without_resumed_push_expires_without_another_probe`, `tests/test_client.py::test_status_push_rearms_probe`, `tests/test_client.py::test_stop_shares_timeout_with_probe_wait_and_replacement`, `tests/test_client.py::test_stop_timeout_while_waiting_does_not_cancel_probe` |
