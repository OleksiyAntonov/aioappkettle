<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# aioappkettle — Live verification record

| Item | Value |
| --- | --- |
| Document | Owner-run checks on a real kettle |
| Author | Oleksiy Antonov |
| Related | [Design](design.md), [Requirements overview](requirements/index.md) |

The owner ran these checks on one kettle (firmware 0.4.9) through the system
repository's capture scripts and a development build of the consuming
application. The criterion for `Verified` is defined in the [requirements
overview](requirements/index.md#requirement-attributes). Boil from standby (wake
41) was later confirmed with the same development build. In that test, keep-warm
stop (3C) during heating went unanswered, its timeout invalidated the session,
and a stop queued behind it was never sent. The library now keeps a session that
still receives status after a request timeout and sends the queued command on it
(FR-LIB-009). The retest with the rebuilt development build confirmed this: 3C
(serial 5) went unanswered for 10 s, the queued stop (3A, serial 6) was sent on
the same session at the moment of the timeout, without a reconnect, and was
acknowledged 0.7 s later; heating stopped. No late 3C reply arrived. In a later
step, keep-warm start (3B) sent while heating was likewise unanswered, and a
following stop was acknowledged.

A standalone 4A with duration 3 was acknowledged and
started keep-warm; the reported countdown went from 3 to 2 to 1 minutes.
In one ready-state observation at 65 °C, the target changed from 80 to
65 °C after 4A; this is not proof of a universal target rule. After natural
completion, ready status twice reported 3 minutes, whereas after manual
3A stop it reported 0. After power cycling, needs re-seat reported raw
level approximately 720–730; after reseating without changing the water,
ready reported approximately 790–800. The cause is unknown. Later,
the updated build showed an unknown level in needs re-seat and a raw level
of 841 after reseating. At 59 °C, 4A `03` received `C8` but no keep-warm
transition was observed. After supervised heating to 70 °C, 4A `03`
received `C8` and started a cycle which counted down 3, 2, 1, then returned
to ready with a reported duration of 3 minutes. The owner later confirmed
60 °C as the boundary. A separate 4A `03` in standby at 66 °C returned
`00`. These observations predate the library's status guard.

An owner-run, separate diagnostic sent API 33 with empty
content while the kettle was ready at 19 °C. One attempt timed out; a later
attempt returned an API 33 reply beginning with `C8`. Its Across length and
checksum were not checked. The owner confirmed that the second and third
length-prefixed fields match the Wi-Fi name and MCU firmware version; the
fifth matches the owner's 2400 W nominal rating. That diagnostic alone did not
verify the Wi-Fi version, other fields or the library implementation. See
FR-LIB-017 in the evidence table below for the subsequent integration run.
No device identifiers, network names or raw captures are reproduced here.

The owner-run schedule diagnostic
sent API 43 once, with empty content, after checking the identity in an
initial A4 frame. An API 43 reply with matching serial 1 and leading `C8`
arrived approximately 0.67 s after the request. Offline inspection of the
supplied reply confirmed that its declared Across length equals its actual
29-byte prefix-through-checksum length and that its checksum matches the
calculated value. This verifies one successful diagnostic read, not a
library or integration operation. The reply contains 15 bytes after the
acknowledgement. The third-party schedule field order suggests type 0,
target 100 °C and zero start, boil-time, brew, delay and keep-warm fields;
these meanings and the remaining name/user-ID encoding are not yet
confirmed. No schedule write (API 44) was sent. The observation does not
prove that a schedule is absent or that reading cannot affect device state.

A later owner-run diagnostic sent API 48 once
with prefix 0100 and empty content. The matching API 48 reply (serial 1)
arrived approximately 0.19 s later with a single content byte 00, not C8.
Offline inspection confirmed the 14-byte prefix-through-checksum length
and the checksum. Under this project's acknowledgement convention, this
is a rejection, not a successful update-status read. It provides neither
an update status nor evidence that the firmware is current or that the
operation is universally unsupported. The diagnostic originally reported
`reply` for any matching response; it now distinguishes rejection and
unrecognized content from an accepted reply. No firmware update was
initiated, and no update-status library or integration feature is verified.

Another owner-run diagnostic sent
API 49 once with prefix 0000 and empty content. The matching API 49 reply
(serial 1) arrived approximately 0.87 s later with a single content byte
00. Offline inspection confirmed its 14-byte prefix-through-checksum
length and checksum. The updated diagnostic correctly reported `rejected`.
As with API 48, this is not a successful update-status read and supplies
no firmware-version or update-availability information. The reason for
rejection remains unknown; this observation does not establish universal
lack of support. No firmware update was initiated.

The owner hypothesizes that APIs 48/49 may be intended for use during
Wi-Fi reconfiguration and firmware-upgrade workflows. This is unverified:
the replies above establish neither those preconditions nor the reason
for rejection. No Wi-Fi change or firmware upgrade is authorized to test
this hypothesis. The subsequent owner-run diagnostic used one API 31 heartbeat
with prefix 0100 and empty content, following the third-party description.
The diagnostic does not send periodic heartbeats.

The owner then sent API 31 once and received
an API 31 packet with matching serial 1 approximately 0.17 s later. Its
content is empty, without either C8 or 00. Offline comparison confirmed
that the Across packet is byte-for-byte identical to the request; its
13-byte prefix-through-checksum length and checksum match. This is an
observed heartbeat echo, not an explicit acceptance or rejection. The
diagnostic initially classified it as `unrecognized_reply`; it now labels
an exact API 31 echo separately. This does not verify a session-lifetime
benefit, a periodic heartbeat interval or a library/integration feature.
No periodic transmission has been implemented or tested.

The owner-run rename diagnostic first read the setup-hotspot
`AP_ssid` through discovery. One initial attempt timed out during the TCP
identity check and sent no write. A subsequent attempt verified the identity
and sent API 45 exactly once with prefix 0100 and content `04`, the ASCII
byte length, and the literal test string. A matching serial-1 reply contained
`C8`; offline inspection confirmed its 14-byte prefix-through-checksum length
and checksum. Three subsequent discovery replies reported `AP_ssid` equal
to the transmitted string, without adding `AK_`. The initial diagnostic's
`change_unconfirmed` result reflected an incorrect expectation of an automatic
prefix, not an absence of the observed change. The diagnostic now compares
the literal string and permits underscores for exact restoration of a known
original SSID. No private names or raw captures are reproduced here.

This initial wire/read-back evidence verifies a setup-hotspot SSID change, not a
library or HA rename operation, a universal name format, legacy-app display
behavior, or persistence across a power cycle. The owner observed that the
vendor app displayed a name without the setup hotspot's `AK_` prefix; that app
convention must not be assumed to be device-side behavior. The owner
subsequently confirmed that the vendor app displayed the new unprefixed test
string, verifying the displayed-name change on this unit.

Two subsequent owner-run API 45 requests reused serial 1: one attempted to
restore the original prefixed AP name, and another supplied the original
displayed name without a prefix. Neither received a matching reply within
30 seconds; three discovery reads after each still showed the test string.
These are unconfirmed changes, not explicit rejections, and do not establish
that underscores or the prefix are unsupported. Offline reconstruction found
valid request lengths and checksums; this alone does not prove device receipt.

The owner then repeated only the unprefixed-name experiment with serial 2.
The diagnostic recorded its exact outgoing packet with the IMEI masked.
A matching serial-2 API 45 reply contained `C8` approximately 0.26 seconds
after the send-attempt record; offline inspection confirmed its 14-byte
prefix-through-checksum length and checksum. Discovery reported the requested
literal string, and the owner confirmed the original displayed name in the
vendor app. The owner explicitly chose to retain that unprefixed AP name,
not restore the initial `AK_`-prefixed AP name.

At that stage, success with serial 2 suggested the repeated-serial hypothesis;
the later controlled tests below refute blocking based on the serial alone.
The diagnostic allows an explicit serial from 1 to 255 and matches it in the
reply; it never retries or increments automatically.

The owner then kept HA and the vendor app disabled throughout a three-request
cycle. Serial 3 with the test string timed out after 30 seconds; three discovery
reads still showed the original unprefixed AP name. Serial 4 with the same test
string received `C8` and changed the AP name. A second serial-4 request with the
original unprefixed string also received `C8` and changed it back. All three
initial status frames reported Ready. The second change rules out a stale
acknowledgement as the sole evidence: discovery confirmed both actual changes.
This refutes an unconditional rule that a repeated serial alone prevents
API 45 execution. A byte-identical repeat of a successful request without a
power cycle was not tested; the two serial-4 requests had different payloads.

The owner subsequently confirmed disconnecting the base from mains power for
approximately five seconds and reconnecting it. A subsequent read again reported
the original unprefixed AP name. There was no separate discovery read
immediately before disconnecting; the preceding successful capture is the last
confirmed pre-restart value. This supports persistence through this specific
power cycle, not a guarantee for all restarts or a verified cache reset.

After that restart, serial 1 with the test string received `C8` and changed the
AP name; a second serial-1 request with the original unprefixed string also
received `C8` and changed it back. Serial 3 with the test string then timed out
after 30 seconds, with three discovery reads still showing the original
unprefixed string. Its Across request bytes matched the unsuccessful
pre-restart serial-3 request. The reported state was Ready in all three
post-restart identity frames. Thus serial 1 is usable and its repetition alone
does not cause rejection; this particular serial-3 request remains unexplained.
Do not blacklist serial 3 or assume changing serial or restarting fixes every
timeout. These failures contain no explicit rejection acknowledgement.

The owner could not use the vendor app during the final checks, so assessment
uses only captured replies and discovery, not a new app-display confirmation.
The final AP name was the owner-selected original unprefixed string. General
deduplication behavior, library operations and an HA rename entity remain
unverified. The following separate series investigated names and lengths.

The owner-run diagnostic added opt-in name experiments while retaining its
default 1-16-character ASCII letter/digit/underscore restriction. With
`--experimental-name`, it permits printable names up to 32 encoded bytes,
excluding empty names, control characters and leading/trailing whitespace.
These are diagnostic safety limits, not established firmware requirements.
`--name-encoding utf-8` requires that opt-in and selects UTF-8 for both the
name payload and discovery decoding; ASCII remains the default. Each outgoing
record includes the encoding, byte count, character count and masked packet.

In the subsequent series, every write used serial 4. The original prefixed
8-byte ASCII AP name received `C8` and was read back exactly, confirming that
the previously unsuccessful underscore/prefix example was not inherently
unsupported. ASCII names of 16, 17 and 32 bytes each received `C8` and exact
read-back without truncation. A single ASCII letter also succeeded. Thus 16
is not the firmware maximum; at least this 32-byte ASCII example is supported.
Names above 32 bytes and empty names were not tested; the exact maximum and
acceptance of every intermediate length remain unknown.

A 7-byte ASCII name with a hyphen timed out after 30 seconds, with three
discovery reads still showing the preceding 32-byte AP name. A 7-byte
underscore control and its single-character space variant both received `C8`
and exact read-back. A second 7-byte hyphen variant, differing from the failed
one only in the final digit, also received `C8` and exact read-back. Therefore
the hyphen is not categorically forbidden; the first timeout remains
unexplained and is not an explicit rejection. No character blacklist or
checksum-specific workaround follows from these observations.

The owner explicitly approved UTF-8 experiments after the ASCII checks.
A 5-character Latin name containing an umlaut used 6 UTF-8 bytes, and a
4-character Cyrillic name used 8 UTF-8 bytes. Both received `C8` and exact
discovery read-back. A repeat of the Cyrillic command encountered the already
changed baseline and correctly sent no write; the owner supplied the preceding
successful capture separately. These observations support those particular
UTF-8 names and byte-length encoding, not all Unicode characters, normalization
forms, a 32-byte Unicode maximum, or broadcast-hotspot/client compatibility.
At that stage the production library's ASCII discovery decoder was unchanged;
the private diagnostic's UTF-8 support was not yet a production feature.

Finally, a separate owner-run write restored the selected original unprefixed
ASCII AP name with `C8` and exact discovery read-back. The vendor app was not
used to verify this series. No new power cycle was performed for these names,
so their restart persistence is not established. All captures remain private.

The owner subsequently repeated the previously unsuccessful 7-byte hyphen
name with serial 4, starting from the original unprefixed AP name. The exact
same Across request that had timed out now received a matching `C8`, followed
by exact discovery read-back. Both tested hyphen variants, including the
original failing example, are therefore supported. The earlier timeout's
cause remains unknown; neither the name nor that particular packet is
inherently rejected.

The owner selected a separate 32/33-byte boundary experiment before finalizing
the name-length requirement. The private diagnostic's `--test-33-byte-name`
flag requires both the ordinary experimental opt-in and explicit write
confirmation, and accepts exactly 33 encoded bytes. Without it the existing
32-byte cap is preserved; larger values remain locally rejected. Offline tests
cover ASCII and UTF-8 byte lengths, frame length/checksum, pre-I/O rejection
and one-write/read-back behavior. These tests do not establish device support.
A fresh 32-byte ASCII control received `C8` and exact discovery read-back.
Its 33-byte extension, adding only the final ASCII digit with the same
serial 4, also received `C8` and exact read-back without truncation. A separate
UTF-8 name consisting of 16 umlaut characters used 32 bytes and likewise
received `C8` and exact read-back. Thus the firmware accepts at least this
33-byte ASCII example; neither 32 nor 33 is an established firmware maximum.
No names above 33 bytes or actual setup-hotspot broadcasting were tested.

**Owner-approved name-length decision for future rename support:** accept
only a non-empty literal name whose UTF-8 encoded length satisfies
`1 <= len(name.encode("utf-8")) <= 32`. Count the complete supplied string,
including any explicit prefix, not Unicode characters. Reject empty or
oversized input before network I/O; do not truncate or silently alter the
name. This is the selected application policy, despite the observed acceptance
of 33 ASCII bytes, not a measured firmware limit. No hyphen prohibition is
justified by the tested names. That decision alone did not add API 45 to the
public command profile or implement production Unicode discovery.
The private 33-byte test flag remains a diagnostic-only exception.

The owner subsequently requested production implementation of this decision.
FR-LIB-019 now implements UTF-8 discovery, literal `KettleInfo.name` and
`async_set_name`, with the 1-32-byte limit validated before network I/O.
Only API 45 uses request prefix `0100`; its ACK is matched by API and serial.
The write and one exact discovery read-back after the diagnostic's one-second
settling interval share the client lock. Errors remain explicit, and no write
is retried or restored. Name payloads and replies are redacted in debug logs;
their protocol events retain metadata only. For diagnostics, malformed API 36
status lengths are the exception: the opt-in protocol journal records their
raw status content. Other command prefixes and reply matching are unchanged.
The private diagnostic alone did not verify the library name API or HA text
entity; see FR-LIB-019 below for the subsequent integration run.

After these checks, a separate owner-run write restored the selected original
unprefixed ASCII AP name with a matching `C8` and exact discovery read-back.
The vendor app and restart persistence were not checked in this series.
No further boundary writes are needed for the selected application policy.

| Requirement | Confirmed on the kettle | Verified by tests only | Pending live check |
| --- | --- | --- | --- |
| FR-LIB-001 | Wire frames in both directions | Malformed frames | — |
| FR-LIB-002 | `KeepConnect`, first frame without a request, `app_cmd` 62 requests answered with the same API, reply checksum, persistent session reuse | Serial number wrap-around, timeouts and error mapping | — |
| FR-LIB-003 | Broadcast probe and replies (kettle pick list during setup) | — | — |
| FR-LIB-004 | Standby, ready, heating, off base and needs re-seat states; temperature and target; readings hidden off base; level hidden in needs re-seat; keep-warm countdown observed. Read-only status observations showed code 0 followed 3 min later by code 2 with 42 °C and 0 mL; code 3 followed reseating with water (1197 mL about 35 s later). An empty-kettle cycle showed code 0, code 2 with the same 42 °C / 0 mL 3 min later, then code 3 on reseating with 0 mL. After installing the development bundle with the contextual parser, a second empty-kettle cycle showed code 0, code 2 about 3 min later with temperature and volume unknown, then code 3 on reseating with 25 °C and 0 mL. After the owner installed the local development bundle and restarted the caller, the caller loaded the entry and reported Connected on; State was standby (code 2), On base was unknown, and temperature and water volume were unknown (target 40 °C). This confirms unknown-position handling and suppression of stale readings after a new session without a position seed. A second standby restart confirmed position seeding (see below). These observations did not exercise the push-silence watchdog. After a natural push silence, probe timeout and automatic reconnect, the first standby push on the new session kept on base, temperature and water level (see Overnight push-silence evidence). | Unknown state codes, short status block; sequence logic and position tracking; one update per frame in receive order (first frame, frames awaiting another reply, buffered push after a reply); foreign-IMEI frames ignored; position forgotten when a session ends or the push deadline expires; late API 36 replies quarantined without restoring position or readings | — |
| FR-LIB-005 | Boil, stop, standby and standalone 4A acknowledged; three-minute countdown; boil refused off base; boil from standby (wake 41); stop queued behind an unanswered command sent and acknowledged; 3A stopped active keep-warm. HA showed Start keep-warm unavailable in ready and standby at 19 °C; no press was attempted. Owner-run protocol journal (session 3): boil to 65 °C without keep-warm (41, 39), ready at 65 °C; Start keep-warm with 3 min sent status request 36 (serial 8), received ready/65 °C about 1 s later and then sent 4A (serial 9) 2 ms later, acknowledged 200; countdown 3 min; 3A (serial 10) about 28.5 s after 4A acknowledged, ready. A direct library call refused boil in standby after removal without sending 41 or 39 (see below). After an automatic reconnect with standby position, temperature and water volume unknown, the owner pressed Boil in the HA card. Core logs show API 41 sent and acknowledged (`C8`), followed by API 39 sent and acknowledged (`C8`) on the connected session, with no replacement connection between the commands. The next reported state was heating (code 4), target 100 °C and water level raw 1254; subsequent reports continued to show heating. This confirms card dispatch with unknown volume and live wake-then-boil after reconnect. With keep-warm duration 3 min, the owner pressed Start keep-warm in the HA card. Core logs show that the integration reconnected before the status pre-read because a late reply was possible, sent API 36 and then API 4A (content `03`), which was acknowledged (`C8`) about 1 s after API 36. Keep warm (code 5) was reported about 1 s later with 79 °C and a remaining time of 3 min. The owner pressed Stop about 43 s later, and ready was reported about 1 s after Stop. Status pushes arrived about once per second throughout. A follow-up after the owner rebuilt and restarted the integration confirmed the `mm:ss` countdown by owner report. Core logs show API 41 and API 39 acknowledged (`C8`), followed by keep-warm (code 5) at 70 °C; a read-only snapshot showed `remaining_seconds: 161`. Notification behavior was not separately described. Stop after this keep-warm start was confirmed by state: standby (code 2) was reported with 69 °C and 0 min remaining; the 3A log line itself was not in the filtered log window. A follow-up library change uses the newest pushed status instead of the API 36 pre-read before 4A. In the next test, entity timestamps showed Start keep-warm 19 s after Boil and Stop 26 s after Start keep-warm; HA reported ready 1 s after Stop with 68 °C, target 68 °C and 0 min remaining. These states confirm the button activations and final state only. The user later clarified that HA had not been restarted after installing the bundle, so whether the updated library code was loaded is unconfirmed. No core log records were available for the test interval despite protocol logging being on; therefore API 36 absence and API 4A acknowledgement were unverified in that test and were confirmed later. On a surviving persistent session, boil sent 41 and 39 and keep-warm sent 4A without an API 36 pre-read or reconnect (see Overnight push-silence evidence). | Duration validation, status guard rejections (standby, unknown or below 60 °C) and failures, no fallback on NACK; stop queued behind a closed session; boil refused by a push received after the status reply or by unknown position after push silence; a conflicting quarantined reply vetoes pending wake or heating writes without blocking Stop | None required for release; a natural API 39 rejection with its single wake-and-retry has not occurred and is recorded if observed (owner-accepted test-only evidence). The conflicting late-reply veto remains covered by loopback tests. |
| FR-LIB-006 | Discovery reply fields, base flag and raw level, unicast probe | Malformed replies, missing fields, other IMEI | — |
| FR-LIB-007 | Reachability check during reconfiguration | No bytes sent; reuse of a healthy session | — |
| FR-LIB-008 | Not applicable (calculation only) | Interpolation, clamping, extrapolation, storage | — |
| FR-LIB-009 | Pushed status in all observed states; connection loss after unplugging the base and reconnection; request timeout keeps the session and a queued stop is sent and acknowledged on it. Natural push silence on an open session: one read-only probe at the 45 s deadline, probe timeout, session replacement and resumed pushes; matching-serial push completed a status read without reconnect; 14 h stable session (see Overnight push-silence evidence). Window journal 2026-12-26/27: 43 late request serials cleared the pending reply within 0.002–14.3 s, and a match after 174 s was ignored as designed (see Late-reply window journal). | Malformed status, 45 s watchdog, no command replay, release on exit, late reply discarded; only the observed push envelope rearms recovery in loopback tests | None required for release; recovery by a successful probe has not occurred and is recorded if observed (owner-accepted test-only evidence). |
| FR-LIB-010 | Setup by DNS name; wrong DNS name and IP address rejected on reconfiguration | IPv6, URLs and invalid IPv4 rejected; resolution at every connection | — |
| FR-LIB-011 | Real IMEI in the kettle's TCP frames (shown as serial number) | Missing or foreign IMEI, later frame with another IMEI | — |
| FR-LIB-012 | Owner-run HA status/control and name operations used the supported APIs; archived HA logs showed matching API/serial request-reply pairs for APIs 39, 3A, 41, 42 and 4A (OP-10). | Inspection confirms the client call sites use only APIs 33, 36, 39, 3A, 41, 42, 45 and 4A; encoder tests reject all other API codes, and discovery tests cover the probe. Forbidden and out-of-scope requests are not sent for live verification. | — |
| FR-LIB-013 | — | Inspection confirms TCP and unicast probes use the configured/resolved host, broadcast discovery uses its selected broadcast address, and the library has no built-in cloud endpoint; resolver and destination behavior are covered by tests. This is not a packet-capture claim and does not establish network isolation or control kettle traffic. | — |
| FR-LIB-014 | Not applicable: dangerous command must never be sent | Encoder rejects API 47, alternative hex spellings and arbitrary payloads; inspection confirms no client operation or override | None; no live test permitted |
| FR-LIB-015 | Not applicable: dangerous command must never be sent | Encoder rejects API 35, alternative hex spellings and arbitrary payloads; inspection confirms no client operation or override | None; no live test permitted |
| FR-LIB-016 | Not applicable: unsupported operations are excluded | Encoder rejects 46, 3F, 52, 53 and 3E, alternative hex spellings and arbitrary payloads; no client operation, override or re-pairing exception | None; local-only verification |
| FR-LIB-017 | Owner-run HA startup: one empty API 33 request on the existing session, reply serial `2` matching the request, reply content redacted in Core logs. HA diagnostics reported MCU `1.2`, `2400 W` nominal and a redacted Wi-Fi name; the enabled Wi-Fi sensor had a value. Earlier manual diagnostic confirmed the `C8` reply and Wi-Fi name. | Standalone API 33 and public raw-return path, bad acknowledgements and malformed fields | — |
| FR-LIB-018 | Owner-run HA protocol journal (schema 1): capture start/stop, connection attempts, TCP connected, session ready/closed/failed, KeepConnect sent/echo, request sent/timeout, received API/serial/size/acknowledgement, every pushed status including unchanged repeats, malformed frame and status timeout events with wall-clock and monotonic timestamps and session numbers; a search found no IMEI, IP address, SSID, raw frame or response content. That journal predates the recovery probe events. Recovery journal: `status_timeout`, `status_probe_sent`, `status_probe_timeout` with the starting `timeout_s`, `session_failed`/`session_closed` and the next session in order, with timestamps and session numbers and no private fields (see Overnight push-silence evidence). Journal 2026-12-25/26: `handshake_timeout_s` on every connection attempt and `late_status_reply` with `serial`, `push_envelope` and `status_reply_pending` (see Dev-bundle journal for the late-reply and handshake changes). | Queue overflow loss marker, passive attach/detach without added traffic or file I/O; probe send, completion, timeout and grace-expiry events in loopback tests, including the original probe timeout when configuration changes during the probe; `malformed_frame` layer, size, parser reason and Across header without content; `late_status_reply` and `late_status_reply_ignored` with `age_s` | None required for release; `status_probe_completed` and `status_probe_grace_expired` have not occurred and are recorded if observed (owner-accepted test-only evidence). The owner accepted the loopback tests for the `malformed_frame` fields (2026-12-26); a live occurrence is recorded if observed. `age_s` and `late_status_reply_ignored` are confirmed with the FR-LIB-009 window check. |
| FR-LIB-019 | Owner-run HA rename and exact name read-back; private diagnostics also covered matching API/serial C8, hyphens, 32/33 ASCII bytes and 32 UTF-8 bytes | Public API validation, prefixes, serialized read-back, mismatches, wrong serial, no retry, privacy | — |
| FR-LIB-020 | Not applicable: excluded operations must never be sent | Encoder rejects every API outside the eight-code allowlist, including arbitrary payloads, aliases and unknown codes; no smart-config sender exists | None; local-only verification |
| NFR-PERF-002 | Probe sent 45 s after the last push, timed out after 10 s; close after 5 s and reconnect in about 0.2 s (see Overnight push-silence evidence). | Request timeout bounds probe send and receive; reader expires after one push grace interval without a confirmed push; a caller shares one deadline across probe waiting, replacement and its own requests without cancelling an independent probe | None required for release; grace timing after a successful probe has not occurred (owner-accepted test-only evidence). |

After the owner restarted HA, entity timestamps recorded Boil, then the
keep-warm duration set to 3 min, Start keep-warm 6 s later and Stop 21 s after
Start keep-warm. HA reported ready 1 s after Stop with 69 °C, target 70 °C and 0
min remaining. These entity observations confirm button activations and final
state, not protocol frames. The owner-provided protocol journal reported library
version 0.4.0. At Start keep-warm, session 1 closed and session 2 connected.
Session 2 received a ready/70 °C API 36 status push, then sent a redundant API
36 request 1 ms later; it was acknowledged after 0.56 s. API 4A was sent 1 ms
after that acknowledgement and acknowledged after 3.72 s, and keep-warm (code 5,
3 min) was reported. Stop API 3A was acknowledged 0.55 s after it was sent;
ready (code 3, 69 °C) followed about 1.0 s later. This confirms the command and
stop path, but not the no-36 fast path on a surviving push session: the old
session had already closed, so the replacement-session fallback ran. A
subsequent library fix now checks for a status received during
replacement-session setup before requesting API 36. Its regression test and full
`make check` pass.

The next owner-run retest, after installing the rebuilt
bundle and restarting HA, confirmed the no-pre-read path for FR-LIB-005 on
an existing session. The journal (library version 0.4.0) recorded a Ready
status push at 70 °C, followed about 14.2 s later by API 4A without a
separate API 36 request or a reconnect. API 4A received ACK 200 after 0.91 s;
Keep Warm was reported about 1.0 s later. Stop API 3A was sent about 30.6 s
after API 4A, received ACK 200 after 0.81 s, and Ready at 69 °C was reported
about 1.0 s later. The only API 36 request in the capture was part of
startup, not Start Keep Warm. This retest did not exercise a replacement
session during Start Keep Warm; that case remains covered by the loopback
regression test, with live confirmation still pending.

In a later test, the owner induced a network interruption by disabling the
router rule that allows HA to reach the kettle and dropping the existing
connection; the kettle stayed seated, powered and in standby. Exact block and
unblock times were not recorded. The journal shows the last status push and
`status_timeout` (45 s) 45.0 s later, confirming the push deadline. No
`status_probe_sent` followed: the session failed 1 ms later and HA logged "No
status while a request is pending". No request was outstanding (APIs 4A and 3A
had been acknowledged), so the probe guard was blocked by the session's
possible-late status-reply flag. This flag was most likely set by the startup
API 36 exchange of the preceding retest, whose reply was classified as a push.
The earlier reconnect before an explicit API 36 read is consistent with this.
The journal does not record envelope details, so the classification is inferred.
Replacement attempts 5 s and 25 s after the failure timed out after 10 s; the
attempt 55 s after the failure connected and reported standby, on base, 63 °C
and water level raw 1247. Base position was retained through the induced
reconnect. No control command was sent. Because the interruption was induced and
the probe was not sent, the FR-LIB-009, FR-LIB-018 and NFR-PERF-002 probe checks
remain pending.

The owner then supplied a new protocol journal from the 0.4.0 instrumented
build. Its startup API 36 frame was marked `push_envelope: true`; later status
frames were also push-envelope frames. After the last status arrived, 45 seconds
later the journal recorded `status_probe_skipped` with `request_waiting: false`,
no unanswered APIs, and `status_reply_pending: true`. No `status_probe_sent`
followed. This confirms that a push-envelope API 36 reply sets the pending-reply
guard and that the guard prevents the silence probe even after subsequent status
pushes. This confirms the diagnostic cause, not the desired recovery behavior:
no probe was sent and the session failed. Subsequent attempts timed out and
later failed with `OSError`. A later read-only snapshot showed temperature and
target as unavailable. An extended export of the same capture shows automatic
reconnection after access was restored: the first valid status reported standby,
on base and valid temperature and raw water-level readings. The information
request (API 33) timed out separately; status pushes continued on the same
connection. No control command was sent. The live push-envelope and
skipped-probe diagnostics are confirmed; successful probe, probe-result/timeout
and recovery checks remain pending under FR-LIB-009, FR-LIB-018 and
NFR-PERF-002.

The same capture shows the API 36 request used serial 1 and the
push-envelope API 36 frame about 0.99 s later also used serial 1. This
provides direct evidence that this frame matched the active read, rather than
being an unrelated status push. The implementation now treats that exact
match as a completed read without retaining the possible-late-reply guard;
pushes with a different serial and cancelled or timed-out reads remain
quarantined. A completed watchdog probe now grants one grace interval and
cannot trigger a second probe without a subsequent push. Loopback tests cover
the matching and mismatched cases, plus push and explicit replies to the
probe. Full `make check` passes (359 tests).

After the owner installed the updated development bundle and restarted the
caller, the new export covered about 39 s. The initial
API 36 request received a valid push-envelope reply with the same serial
about 0.89 s after the send. Three later status pushes arrived about 8.5,
14.3 and 15.1 s apart, all reporting standby with the base position and
readings available. The caller reported connected. No status gap reached
45 s, so this confirms startup and normal push delivery on the updated
bundle, but does not show whether the watchdog guard permits the probe.
The later overnight capture (see Overnight push-silence evidence) showed
silence on an open session, the probe and its timeout outcome, and status
after automatic recovery.

The owner restarted the caller within 120 seconds of confirming the kettle was
seated. Afterwards, the read-only state was ready (code 3), On base on,
temperature 21 °C and water volume 0 mL. Because code 3 independently
establishes the position, this restart does not distinguish a restored seed from
a fresh status.

Later, without touching the kettle, the owner let it enter standby (code 2).
About 2 min later it was still in standby with On base on. The owner restarted
the caller without moving the kettle or using its controls. The startup log
recorded standby (code 2), temperature 21 °C, target 40 °C and raw level 0. The
entities initialized about 4 s later in standby with On base on, Connected on
and water volume 0 mL. Unlike the earlier code 3 observation, this startup
status cannot establish position on its own; it confirms that a short caller
restart preserved the seated position via the seed.

After the owner started Boil from the HA card, Core logs later showed
standby (code 2) with 95 °C and raw water level 1254. About nine minutes
after that, the owner confirmed that the card still
displayed temperature and volume in standby. A read-only HA snapshot showed
Connected on, On base on, 88 °C and 1420 mL. This confirms that readings
remain available in standby after heating establishes the seated position
(FR-LIB-004). Retention across an interruption with a previously known position
remains a separate live check.

Later, while standby, the owner pressed Boil on the HA card again. Core logs
show API 41 sent and acknowledged (`C8`), then API 39 sent and acknowledged
(`C8`) without a replacement connection. About 2 s after the press, the kettle
reported heating (code 4), 83 °C, target 100 °C and raw water level 1254. A
read-only HA snapshot then showed Connected on, On base on, heating, 83 °C and
1420 mL. This confirms repeat Boil from standby starts heating on the first
press (FR-LIB-005).

The owner then restarted Home Assistant while the kettle remained seated in
standby. The integration reconnected about one minute later and immediately
reported standby (code 2), 93 °C, target 98 °C and raw water level 1254. A
read-only snapshot then showed Connected on, On base on, standby, 92 °C and 1420
mL. This confirms position and readings restore after a Home Assistant restart
with a known seated position (FR-INT-030, FR-LIB-004).

After the owner removed the kettle from the base, the
integration reported off base (code 0); the read-only snapshot showed
Connected on, On base off, and unknown temperature and volume. The owner
confirmed the card's Boil control was disabled. No API 41 or API 39 was sent
in the observed test window. This confirms off-base measurement suppression and
the card's off-base command gate (FR-LIB-004, FR-CARD-009).

After the owner safely reseated the kettle, Core logs reported ready
(code 3), and a read-only snapshot then showed
Connected on, On base on, ready, 79 °C and 1407 mL. This confirms that base
position and readings recover after reseating (FR-LIB-004).

The owner's direct library check on one persistent session reported ready
(code 3), off base (code 0) 8 s later and standby (code 2) with
`on_base=False` 3 min after that, without reseating.
The caller then invoked `async_boil(40)`. Only status request 36 was logged as
sent. About 1 s later the library reported standby with `on_base=False` and
raised its local `AppKettleCommandRejectedError` (`Kettle is not on its base`,
no rejected API). Neither wake 41 nor boil 39 was sent.

The diagnostic printed `INCONCLUSIVE` because it expected a `Received API 36`
debug line. The library intentionally omits that line for status frames,
including on this path. The local refusal is reached only after the status
request returns a decoded status; a timeout, protocol error or device
rejection does not produce that refusal. The status and send logs plus the
local exception establish the required behavior without a raw reply capture.

In another test, the owner started a boil from standby at 58 °C with a 70 °C
target. API 41 and API 39 were acknowledged (`C8`); the kettle reported heating
at 57 °C and then 62 °C. The owner sent Stop (API 3A) during heating; it was
acknowledged (`C8`), and the kettle reported ready at 64 °C. This Stop preceded
the keep-warm start. The owner then pressed Start keep-warm for 3 min. A
possible late reply caused a reconnect before the status pre-read; the empty
malformed frame during reconnect was ignored. API 36 reported ready at 67 °C,
API 4A (`03`) was acknowledged (`C8`), and the kettle entered keep-warm (code 5)
at 67 °C with 3 min remaining. A read-only observation shortly afterwards showed
keep-warm still active. The old HA remaining-time sensor exposed
`reported_minutes: 3` but not `remaining_seconds`.

After the owner rebuilt the integration bundle and restarted HA,
the owner confirmed that the `mm:ss` countdown worked. Core logs show API 41
and API 39 acknowledged (`C8`), followed by keep-warm (code 5) at 70 °C. A
read-only snapshot showed `remaining_seconds: 161`; a later snapshot showed
100 seconds, confirming that the exposed seconds value decreased during the
cycle. The notification result was not separately reported. At the later
snapshot the kettle was still in keep-warm; the owner subsequently confirmed
pressing Stop. Core logs then reported standby (code 2), 69 °C and 0 min
remaining, followed about 2 min later by standby at 68 °C and 0 min.
A read-only snapshot confirmed standby and `remaining_seconds: 0`. This
verifies the post-start Stop outcome; the filtered log window contained no
matching API 3A entry, so the state outcome is confirmed but its command
acknowledgement is not.

## Overnight push-silence evidence

The owner supplied a protocol journal (schema 1, library 0.4.0, push deadline
45 s, KeepConnect heartbeat off) covering about 17 hours after an HA restart
with the current build. A search found no IMEI, IP address, SSID, raw frame or
response content. Times are UTC.

- **Session 1, lifted kettle.** Pushes arrived about every 15 s. At 18:14:14
  the kettle was lifted and pushes on that session stopped. Exactly 45 s after
  the last push, the library sent one read-only probe (API 36, serial 3,
  `status_probe_sent`). It was not answered; `status_probe_timeout` reported
  `timeout_s` 10.0, the session failed with `AppKettleTimeoutError` and closed
  5 s later.
- **Session 2, recovery and commands.** The new session connected at once and
  received an off-base push. Its API 36 request (serial 4) was answered by a
  push-envelope frame with the same serial 1.3 s later, which completed the
  read without quarantine or reconnect. After reseating, Boil sent 41 and 39
  (both acknowledged 200) with no API 36 before them and no reconnect; heating
  followed 1 s later. When the kettle reported ready at 70 °C, Start keep-warm
  sent 4A (5 min) without an API 36 pre-read; it was acknowledged after 0.76 s,
  keep-warm counted down 5 to 1 min, then ready and standby followed.
- **Session 2, natural silence.** At 21:13:14 pushes stopped while the kettle
  stood idle in standby. After 45 s the library sent one probe (serial 9); it
  timed out after 10.0 s, and the session failed and closed after 5 s.
- **Session 3, retained position.** The replacement connected in 0.22 s. Its
  first push was standby (code 2), which does not establish position, and it
  reported on base, 35 °C and raw level 1300 from the retained position. The
  API 36 read (serial 10) was completed by a matching-serial push and API 33
  replied. The session then ran for 14 hours to the end of the capture with
  5,206 frames, a median push interval of 15 s, a maximum of 30 s, every
  acknowledgement 200 and no failure or probe.

HA Core logs show matching warnings, `Kettle connection lost: Read-only status
probe timed out`, each followed by `Kettle connection established` about 6 s
later. Each recovery left about 62 s without status: the 45 s deadline, the
10 s probe, 5 s close and about 1 s reconnect. The silent session ignored the
probe while a new connection received status at once, so reconnecting is the
effective recovery path on this kettle.

This confirms on the kettle the push deadline, a single probe and its timeout
outcome with the budget used at the start, session replacement, resumed status,
retained base position, boil and keep-warm without API 36 on a surviving
session, and matching-serial completion. That capture did not exercise
probe completion, grace expiry after a successful probe, or a natural API 39
rejection with its single retry. The owner accepted loopback coverage for
these cases for release. Do not force them on the kettle.

### Follow-up journal

- **FR-LIB-009, FR-LIB-018, NFR-PERF-002:** Seven probes completed with
  `status_probe_completed` and `result: push_resumed`, keeping the same
  connection. In one case a push with a different serial arrived 146 ms
  after the request, followed by a frame with the request serial. When pushes
  stopped again, the journal recorded `status_reply_pending: true` and the
  session was replaced rather than sending another probe. This confirms
  recovery by resumed pushes, not the separate reply-only grace path.
- **FR-LIB-004:** A 12-byte acknowledged API 36 frame previously decoded as
  off base at reconnect; subsequent standby frames inherited that position.
  After a normal off-base/ready sequence restored readings, standby retained
  `on_base: true` with temperature and water level across multiple session
  replacements. The overlong frame did not recur in the follow-up window,
  and no `malformed_status_length` event was recorded. The capture identifies
  library version `0.4.0`, not the exact build. Discarding an overlong frame
  without changing base position is verified by a loopback regression test,
  not by a live recurrence.

## Released integration installation

On 2026-12-21, the owner reported installing the released `appkettle` 0.2.1
integration, which pins `aioappkettle` 0.4.1. This records deployment only;
no post-install behavior checks or new protocol capture were reported. The
overlong API 36 regression remains verified by the loopback test, not by a
live recurrence.

## Released-version journal

The owner captured the protocol journal of the released 0.4.1 library from
2026-12-21 23:44 to 2026-12-25 17:12 UTC: seven captures, 77,428 events, push
timeout 45 s, no heartbeat. The kettle was operated by hand.

- **FR-LIB-004:** All 38,046 status frames had 11 bytes of API 36 content; no
  `malformed_status_length` was recorded. Off-base status occurred only when
  the kettle was lifted. Standby after lifting retained the last confirmed
  position as designed.
- **FR-LIB-005:** Both wake (41) and boil (39) requests were acknowledged.
  Ten heating cycles began from ready without a request, consistent with the
  kettle's own button.
- **FR-LIB-009, FR-LIB-018:** Push intervals had a median of 8 s, a p99 of
  24 s and a maximum of 54 s; 39 exceeded the 45 s deadline. All 38 completed
  probes reported `push_resumed`. 28 probes timed out and were replaced by a
  new session. Of 74 session failures, 42 followed `status_probe_skipped`
  with `status_reply_pending: true`; 37 of those came after a probe answered
  first by a push with another serial. In 38 of 39 such cases the request
  serial arrived later in a push envelope (OP-15). The library now clears the
  possible late reply when that serial arrives; this is verified by a
  loopback test, not yet on the kettle.
- **FR-LIB-002:** 23 handshakes failed exactly at the 10 s timeout, while 19
  succeeded after 8–10 s. Persistent sessions now use a separate 20 s
  handshake timeout; its effect on the kettle is not yet verified.
- **FR-LIB-018:** One Across-layer `malformed_frame` occurred while the kettle
  was set on its base. The event carried no size or header, so its cause is
  unknown. The journal now records the frame size and, for the Across layer,
  the parser reason and header bytes without content.

## Dev-bundle journal for the late-reply and handshake changes

The owner installed a development bundle of commit `aca955d` (journal
`library_version` still reads `0.4.1`; `handshake_timeout_s: 20` identifies
the new code) and captured the journal from 2026-12-25 17:54 to 2026-12-26
12:34 UTC: five captures, 14,918 events, 7,391 status events, no heartbeat.

- **FR-LIB-002:** All 11 connection attempts recorded
  `handshake_timeout_s: 20.0` and succeeded. One handshake took 10.11 s and
  would have failed at the former 10 s limit; the others took 0.2–5.5 s.
- **FR-LIB-009:** Five silence probes timed out and were replaced by a new
  session; none was answered on the silent session. Two status requests made
  at session start timed out after 10 s. After the first, no frame with its
  serial arrived and the next silence deadline recorded
  `status_probe_skipped` with `status_reply_pending: true`, as designed. After
  the second, `late_status_reply` (serial 10, push envelope) was recorded
  18 minutes later, while pushes arrived once per second with consecutive
  serials 3 to 14. That frame was the kettle's own push counter reaching the
  request serial, not a late reply. A genuine late reply clearing the
  pending state was not observed, and the coincidental match is far more
  likely than assumed because the push counter cycles through all serials.
  The owner chose to accept a match only within 90 s of recording the
  possible late reply; later matches are journaled as
  `late_status_reply_ignored`. This change needs a new journal.
- **FR-LIB-018:** `late_status_reply` carried the expected fields. No
  `malformed_frame` occurred. The owner accepted the loopback test as
  evidence for the malformed-frame fields; a live occurrence is recorded if
  observed. FR-LIB-018 is therefore `Verified`; the new `age_s` field and
  `late_status_reply_ignored` event are journal fields of the FR-LIB-009
  window and are confirmed by its pending live check.

## Late-reply window journal

The owner installed the dev bundle with the 90 s late-reply window and
captured the journal from 2026-12-26 12:50 to 2026-12-27 13:51 UTC: two
files, 21,996 events, 10,597 status events, no heartbeat.
`library_version` still reads `0.4.1`; `late_status_reply` carrying `age_s`
identifies the new code.

- **FR-LIB-002:** All 55 connection attempts recorded
  `handshake_timeout_s: 20.0`.
- **FR-LIB-009:** 43 `late_status_reply` events, all in the push envelope,
  arrived 0.002–14.3 s after the possible late reply was recorded and
  cleared it (`status_reply_pending: false`). In each case the next silence
  deadline sent a probe on the same connection instead of skipping it. The
  push envelope does not distinguish replies from pushes, because the kettle
  also sends replies in it. The kettle's own push serials advanced by 1–3;
  none of the 43 request serials continued the preceding push serial, so
  none was a counter coincidence. In the 14.3 s case, status request 40 and
  the following API 33 request 41 had both timed out. Their serials then
  arrived 9 ms apart, before the push counter continued from 20 with 22, 25
  and 28. API 33 is only sent as a reply, so the two frames were genuine late
  replies. The push counter reached 40 on its own 81 s later, after the
  reply had already been cleared. One match
  after 174 s was recorded as `late_status_reply_ignored`; the reply stayed
  pending, and the next deadline recorded `status_probe_skipped` with
  `status_reply_pending: true` and replaced the session. Two further skips
  followed a status request that timed out without any frame carrying its
  serial, as designed. All 38 completed probes reported `push_resumed`.
- **FR-LIB-018:** `late_status_reply` and `late_status_reply_ignored`
  carried `serial`, `age_s` and `push_envelope` as specified. No
  `malformed_frame` occurred.
