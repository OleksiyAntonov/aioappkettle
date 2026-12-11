<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Functional requirements

| Item | Value |
| --- | --- |
| Document | Functional requirements |
| Product | `aioappkettle` library |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| ID prefixes | `FR-LIB` |
| Related | [Requirements overview](index.md), [Design](../design.md) |

Sources (`STK-*`) are stakeholder needs owned by the system repository;
see [ownership](index.md#ownership).

| ID | Requirement | Rationale | Prio | Verif. | Status | Source | Owner |
| --- | --- | --- | --- | --- | --- | --- | --- |
| FR-LIB-001 | The library shall encode and decode wire frames `##00<2-hex-length>{json}&&` and reject malformed frames with `AppKettleProtocolError`. | Basis of all communication. | Must | T | Verified | STK-001 | Library |
| FR-LIB-002 | The library shall send `KeepConnect`, wait for the first decodable Across frame, then send each request as `app_cmd` 62 with a serial number (1–255, wrapping) and wait for the reply with the same API code. Explicitly connected clients reuse the persistent session (FR-LIB-009); standalone calls release one TCP connection per exchange. Handshakes and request sequences shall have configurable timeouts and failures shall map to the library exception hierarchy. | Single-client device; predictable errors. | Must | T | Implemented (persistent session live verification pending) | STK-001, STK-003 | Library |
| FR-LIB-003 | The library shall send a UDP discovery probe `Probe#YYYY-MM-DD-HH-MM-SS-1` to port 15103 and return raw replies with their source address. | Enables discovery. | Should | T | Implemented | STK-003 | Library |
| FR-LIB-004 | The library shall read the kettle status with Across API 36 and decode state (off base, needs re-seat (code 1), standby, ready, heating, keep warm, otherwise unknown) together with the raw state code, temperature, target temperature, the uncalibrated water level and keep-warm remaining (seconds rounded up to minutes); temperature and level shall be `None` off the base. | Monitoring. | Must | T | Implemented (live verification pending) | STK-001 | Library |
| FR-LIB-005 | The library shall provide boil (target 40–100 °C, keep warm 0–30 min), stop (3A), keep-warm start (3B) and stop (3C) and standby (42) commands. Boil shall read the status in the same session, refuse when the kettle is off its base, wake it (41) unless it is heating or keeping warm and then send 39 with the target and keep-warm time. A negative acknowledgement shall raise `AppKettleCommandRejectedError`. | Control. | Must | T | Implemented (live verification pending) | STK-002 | Library |
| FR-LIB-006 | The library shall parse discovery replies into IMEI, firmware version, Wi-Fi network name and the raw JSON details (including the status blob), reject malformed replies with `AppKettleProtocolError`, report missing fields as `None`, decode from a 20-hex-digit `deviceStatus` whether the kettle is on its base (byte 1 non-zero) and, only when on its base, the uncalibrated water level (bytes 6–7, big-endian), report undecodable values as `None`, and read them from one configured kettle with a unicast probe that listens on UDP 15103 for the broadcast reply and accepts only replies from that host and IMEI. | Device information and later discovery without manual IMEI entry. | Should | T | Implemented (layout observed; `deviceStatus` partly decoded, OP-2) | STK-003 | Library |
| FR-LIB-008 | The library shall convert a raw water level into millilitres from at least two calibration points that strictly increase in raw level and volume: clamp below the first point, interpolate linearly between points, extrapolate along the last segment, round to whole millilitres, and store and load the points as `[[raw, ml], …]`, rejecting malformed data with `ValueError`. | Volume from the discovery reply without a decoded status protocol; the sensor is not linear. | Should | T | Implemented | STK-001 | Library |
| FR-LIB-007 | The library shall check reachability by opening and closing a TCP connection without sending any bytes. If it already owns a healthy persistent session, it shall return that session's connection time instead of opening a second socket. | Byte-free reachability check without competing with an active session. | Must | T | Verified | STK-001, STK-004 | Library |
| FR-LIB-010 | The library shall accept an IPv4 address or an RFC 1123 DNS host name as the kettle address, normalise it (trim, lower case, no trailing dot) and reject anything else (including IPv6, URLs and invalid IPv4) with `ValueError`. Host names shall be resolved on every TCP connection and before every unicast probe (IPv4 only), so a DNS change applies at the next reconnect; probe replies shall be matched against the resolved addresses. The client shall expose the IP address of its current persistent session. | Move a kettle between network segments by changing DNS only. | Should | T | Implemented | STK-003, STK-005 | Library |
| FR-LIB-011 | Every TCP session shall record the IMEI reported in the kettle's frames (`imei` field). Sessions that control or read the configured kettle shall fail with `AppKettleIdentityError` and send no Across request when the first frame after `KeepConnect` reports no IMEI or another IMEI, and shall end when a later frame reports another IMEI. `async_read_imei` shall return the reported IMEI after sending only `KeepConnect`, reuse a connected persistent session instead of opening a second socket, and raise `AppKettleIdentityError` when none is reported. | IMEI check that works across routed segments, unlike UDP discovery. | Must | T | Implemented (live verification pending) | STK-004, STK-005 | Library |
| FR-LIB-009 | The library shall offer explicit connect/disconnect and a connectivity property, dispatch valid pushed API 36 status from a single reader, and deliver command replies by API independently of status callbacks. EOF, socket errors, malformed status, request timeout/cancellation or 45 s without valid status shall invalidate the session and notify its owner once. Reconnection shall not replay commands or reuse ambiguous late acknowledgements. Context exit/disconnect shall release the reader and socket. | Real-time updates and reliable connection detection. | Must | T | Implemented | STK-001, STK-003, STK-004 | Library |

## Traceability

| Requirement | Design element | Verification |
| --- | --- | --- |
| FR-LIB-001 | `aioappkettle/frame.py` | `tests/test_frame.py` |
| FR-LIB-002 | `aioappkettle/across.py`, `AppKettleClient._async_session`, `_Session` | `tests/test_across.py`, `tests/test_client.py::test_without_ready_frame_times_out`, `tests/test_client.py::test_serial_wraps` |
| FR-LIB-003 | `aioappkettle/discovery.py` | `tests/test_discovery.py` |
| FR-LIB-004 | `AppKettleClient.async_get_status`, `parse_status` | `tests/test_client.py::test_get_status`, `tests/test_across.py::test_parse_status_heating`, `tests/test_across.py::test_parse_status_off_base_hides_readings`, `tests/test_across.py::test_parse_status_needs_reseat`, `tests/test_across.py::test_parse_status_unknown_state_and_short_block` |
| FR-LIB-005 | `async_boil`, `async_stop`, `async_keep_warm_start`, `async_keep_warm_stop`, `async_standby` | `tests/test_client.py::test_boil_from_standby_wakes_first`, `tests/test_client.py::test_boil_while_heating_skips_wake`, `tests/test_client.py::test_boil_off_base_is_refused`, `tests/test_client.py::test_nack_stops_the_sequence`, `tests/test_client.py::test_simple_commands` |
| FR-LIB-007 | `AppKettleClient.async_check_connection` | `tests/test_client.py::test_check_connection_sends_nothing` |
| FR-LIB-006 | `parse_discovery_reply`, `_decode_device_status`, `async_probe_host`, `AppKettleClient.async_get_info` | `tests/test_discovery.py::test_parse_reply_reference_layout`, `tests/test_discovery.py::test_parse_reply_device_status`, `tests/test_client.py::test_get_info_rejects_other_kettle` |
| FR-LIB-008 | `aioappkettle/calibration.py` (`VolumeCalibration`) | `tests/test_calibration.py` |
| FR-LIB-010 | `aioappkettle/address.py` (`normalize_host`), `_async_resolve_ipv4`, `async_probe_host`, `AppKettleClient.remote_address` | `tests/test_address.py`, `tests/test_discovery.py::test_probe_host_resolves_dns_name`, `tests/test_discovery.py::test_probe_host_unresolvable_name`, `tests/test_client.py::test_persistent_off_base_and_reconnect` |
| FR-LIB-011 | `_Session._check_identity`, `_Session.async_ready`, `AppKettleClient.async_read_imei`, `AppKettleIdentityError` | `tests/test_client.py::test_read_imei_sends_only_keep_connect`, `tests/test_client.py::test_read_imei_without_identity`, `tests/test_client.py::test_read_imei_reuses_persistent_session`, `tests/test_client.py::test_other_kettle_is_never_controlled`, `tests/test_client.py::test_push_from_other_kettle_disconnects` |
| FR-LIB-009 | `_PushSession`, `async_connect`, `async_disconnect`, `connected` | `tests/test_client.py::test_persistent_push_and_commands_share_one_connection`, `tests/test_client.py::test_persistent_off_base_and_reconnect`, `tests/test_client.py::test_persistent_command_timeout_is_not_retried`, `tests/test_client.py::test_persistent_silence_times_out` |
