<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Safety constraints

| Item | Value |
| --- | --- |
| Document | Allocation of system safety requirements to the library |
| Product | `aioappkettle` library |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| Related | [Requirements overview](index.md), [Design](../design.md) |

The kettle's own thermal and dry-boil protections remain the primary safety
functions; the library is not a safety device. The safety requirements
(`SR-*`) are owned by the system repository
([ownership](index.md#ownership)). This page
lists the ones the library implements and how; it defines no new IDs and is
not part of the generated requirement tables. The **Library status** column
reports verification of this library's allocation only; it does not redefine
the system-owned status of an SR. Prohibited operations are verified by
inspection and tests, never by sending them to a kettle.

| SR | Constraint on the library | Library mechanism | Verification | Library status |
| --- | --- | --- | --- | --- |
| SR-002 | Transmit only the allowlisted profile in FR-LIB-020; apart from the explicit name-only API 45, never Wi-Fi scan/provisioning/join, smart-config, schedule, heartbeat, deprecated keep-warm or firmware APIs. | FR-LIB-012, FR-LIB-019, FR-LIB-020, `Api`, [unsupported commands](../unsupported-commands.md) | Inspection, `tests/test_across.py`, `tests/test_client.py::test_simple_commands`, `tests/test_client.py::test_set_name_is_verified_and_private` | Verified |
| SR-003 | Accept stop regardless of the known kettle state, including unknown. | `AppKettleClient.async_stop` (no state precondition); a stop queued behind an unanswered request is sent on the same live session, or on a new session when it closed | `tests/test_client.py::test_simple_commands`, `tests/test_client.py::test_queued_stop_after_unanswered_command_uses_same_session`, `tests/test_client.py::test_queued_stop_reconnects_when_session_closed` | Verified |
| SR-004 | Never retry or replay non-idempotent commands; report failures to the caller. | No retry in `AppKettleClient`; reconnection does not replay commands; a late reply to an unanswered command is discarded | Inspection, `tests/test_client.py::test_persistent_command_timeout_keeps_session`, `tests/test_client.py::test_late_reply_to_unanswered_command_is_discarded` | Verified |
| SR-005 | At most one TCP connection per client, serialised requests and a single reader. | Client lock, `_PushSession` single reader | `tests/test_client.py::test_persistent_push_and_commands_share_one_connection`, `tests/test_client.py::test_persistent_off_base_and_reconnect` | Verified |
| SR-006 | Report undecodable values as `None`, never as a guessed default. | Optional fields of `KettleStatus` and `KettleInfo` | `tests/test_across.py::test_parse_status_unknown_state_and_short_block`, `tests/test_discovery.py::test_parse_reply_device_status` | Verified |
| SR-007 | Allow only the explicit literal-name setting exception; never change joined Wi-Fi, credentials, firmware or other configuration. Wi-Fi setup and adding a kettle, schedule control without confirmed time synchronization, heartbeat, deprecated commands and firmware-update status are outside scope and must not be sent. | FR-LIB-020, `async_set_name`, no other configuration operations | Inspection, `tests/test_across.py`, `tests/test_client.py::test_name_rejection_does_not_probe_or_retry` | Verified |
| SR-008 | Validate target temperature (40–100 °C) and boil keep-warm time (0–30 min), or standalone keep-warm time (1–30 min), before connecting. | `AppKettleClient.async_boil` and `async_keep_warm_start` validation | `tests/test_client.py::test_boil_ranges_are_checked_before_connecting`, `tests/test_client.py::test_keep_warm_ranges_are_checked_before_connecting` | Verified |
| SR-009 | Tests never contact a real kettle. | Loopback test server, pytest-socket | Inspection, `pyproject.toml` pytest options | Verified |
| SR-012 | Send at most one read-only UDP discovery probe per broadcast or unicast call, without retry. Do not periodically poll a healthy session. After 45 s without a valid push, send at most one bounded, read-only API 36 probe. A valid status grants one 45 s push grace period unless it is a confirmed push; a silent or unanswered session expires without another probe. Never send a control command from the watchdog. | UDP discovery: `async_discover`, `async_probe_host`, FR-LIB-003 and FR-LIB-006. TCP watchdog: `DEFAULT_PUSH_TIMEOUT`, `_PushSession`, FR-LIB-009 and NFR-PERF-002. | UDP: `tests/test_discovery.py::test_async_discover_sends_probe_and_closes`, `tests/test_discovery.py::test_probe_host_unicast_from_discovery_port`, `tests/test_discovery.py::test_probe_host_times_out`. TCP: `tests/test_client.py::test_persistent_silence_probe_restores_status_and_command_access`, `tests/test_client.py::test_probe_status_without_resumed_push_expires_without_another_probe`, `tests/test_client.py::test_status_push_rearms_probe`, `tests/test_client.py::test_persistent_silence_times_out`. See [owner-run evidence and pending checks](../live-verification.md). | Implemented [live TCP probe recovery and timing pending; UDP discovery verified] |
| SR-013 | Never send an Across request to a device whose reported IMEI differs or is missing. | `_Session` identity check, `AppKettleIdentityError` | `tests/test_client.py::test_other_kettle_is_never_controlled`, `tests/test_client.py::test_push_from_other_kettle_disconnects` | Verified |
| SR-014 | Explain user-managed network isolation without claiming the library enforces it. | FR-LIB-013, `README.md`, `SECURITY.md`, [protocol security](../protocol.md#8-failure-safety-and-security-considerations) | Inspection | Verified |
