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

The owner ran these checks on one kettle (firmware 0.4.9) on 2026-12-11,
through the system repository's capture scripts and a development build of
the consuming application. The criterion for `Verified` is defined in the
[requirements overview](requirements/index.md#requirement-attributes).
Boil from standby (wake 41) was confirmed on 2026-12-12 with the same
development build. In that test, keep-warm stop (3C) during heating went
unanswered, its timeout invalidated the session, and a stop queued behind it
was never sent. The library now keeps a session that still receives status
after a request timeout and sends the queued command on it (FR-LIB-009).
The retest at 16:48 on 2026-12-12 with the rebuilt development build
confirmed this: 3C (serial 5) went unanswered for 10 s, the queued stop
(3A, serial 6) was sent on the same session at the moment of the timeout,
without a reconnect, and was acknowledged 0.7 s later; heating stopped.
No late 3C reply arrived. At 16:56, keep-warm start (3B) sent while heating
was likewise unanswered, and a following stop was acknowledged.

On 2026-12-12, a standalone 4A with duration 3 was acknowledged and
started keep-warm; the reported countdown went from 3 to 2 to 1 minutes.
In one ready-state observation at 65 °C, the target changed from 80 to
65 °C after 4A; this is not proof of a universal target rule. After natural
completion, ready status twice reported 3 minutes, whereas after manual
3A stop it reported 0. After power cycling, needs re-seat reported raw
level approximately 720–730; after reseating without changing the water,
ready reported approximately 790–800. The cause is unknown. On 2026-12-13
the updated build showed an unknown level in needs re-seat and a raw level
of 841 after reseating. At 59 °C, 4A `03` received `C8` but no keep-warm
transition was observed. After supervised heating to 70 °C, 4A `03`
received `C8` and started a cycle which counted down 3, 2, 1, then returned
to ready with a reported duration of 3 minutes. The owner later confirmed
60 °C as the boundary. A separate 4A `03` in standby at 66 °C returned
`00`. These observations predate the library's status guard.

On 2026-12-13, an owner-run, separate diagnostic sent API 33 with empty
content while the kettle was ready at 19 °C. One attempt timed out; a later
attempt returned an API 33 reply beginning with `C8`. Its Across length and
checksum were not checked. The owner confirmed that the second and third
length-prefixed fields match the Wi-Fi name and MCU firmware version; the
fifth matches the owner's 2400 W nominal rating. That diagnostic alone did not
verify the Wi-Fi version, other fields or the library implementation. See
FR-LIB-017 in the evidence table below for the subsequent integration run.
No device identifiers, network names or raw captures are reproduced here.

On 2026-12-13 at 14:27:37–14:27:38 CET, the owner-run schedule diagnostic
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

On 2026-12-13 at 14:34:51 CET, the owner-run diagnostic sent API 48 once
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

On 2026-12-13 at 14:37:25–14:37:26 CET, the owner-run diagnostic sent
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

On 2026-12-13 at 14:41:52 CET, the owner sent API 31 once and received
an API 31 packet with matching serial 1 approximately 0.17 s later. Its
content is empty, without either C8 or 00. Offline comparison confirmed
that the Across packet is byte-for-byte identical to the request; its
13-byte prefix-through-checksum length and checksum match. This is an
observed heartbeat echo, not an explicit acceptance or rejection. The
diagnostic initially classified it as `unrecognized_reply`; it now labels
an exact API 31 echo separately. This does not verify a session-lifetime
benefit, a periodic heartbeat interval or a library/integration feature.
No periodic transmission has been implemented or tested.

On 2026-12-13, the owner-run rename diagnostic first read the setup-hotspot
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

This initial wire/read-back evidence verifies a setup-hotspot SSID change,
not a library or HA rename operation, a universal name format, legacy-app
display behavior, or persistence across a power cycle. The owner observed that the
vendor app displayed a name without the setup hotspot's `AK_` prefix;
that app convention must not be assumed to be device-side behavior.
The owner subsequently confirmed that the vendor app displayed the new
unprefixed test string, verifying the displayed-name change on this unit.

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
approximately five seconds and reconnecting it. A read at 17:30:30 CET again
reported the original unprefixed AP name. There was no separate discovery read
immediately before disconnecting; the preceding successful capture is the
last confirmed pre-restart value. This supports persistence through this
specific power cycle, not a guarantee for all restarts or a verified cache reset.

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
protocol events retain metadata only. Other command prefixes and reply matching
are unchanged. The private diagnostic alone did not verify the library name
API or HA text entity; see FR-LIB-019 below for the subsequent integration run.

After these checks, a separate owner-run write restored the selected original
unprefixed ASCII AP name with a matching `C8` and exact discovery read-back.
The vendor app and restart persistence were not checked in this series.
No further boundary writes are needed for the selected application policy.

| Requirement | Confirmed on the kettle | Verified by tests only | Pending live check |
| --- | --- | --- | --- |
| FR-LIB-001 | Wire frames in both directions | Malformed frames | — |
| FR-LIB-002 | `KeepConnect`, first frame without a request, `app_cmd` 62 requests answered with the same API, reply checksum, persistent session reuse | Serial number wrap-around, timeouts and error mapping | — |
| FR-LIB-003 | Broadcast probe and replies (kettle pick list during setup) | — | — |
| FR-LIB-004 | Standby, ready, heating, off base and needs re-seat states; temperature and target; readings hidden off base; level hidden in needs re-seat; keep-warm countdown observed. On 2026-12-15, read-only status observations showed code 0 at 22:52:45 followed by code 2 at 22:55:45 with 42 °C and 0 mL; code 3 followed reseating with water at 22:56:24 (1197 mL at 22:56:59). An empty-kettle cycle showed code 0 at 22:58:28, code 2 with the same 42 °C / 0 mL at 23:01:28, then code 3 on reseating at 23:02:47 with 0 mL. After installing the development bundle with the contextual parser, a second empty-kettle cycle showed code 0 at 23:16:01, code 2 at 23:19:02 with temperature and volume unknown, then code 3 at 23:19:30 with 25 °C and 0 mL. On 2026-12-16 at 08:52 UTC, after the owner installed the local development bundle and restarted the caller, the caller loaded the entry and reported Connected on; State was standby (code 2), On base was unknown, and temperature and water volume were unknown (target 40 °C). This confirms unknown-position handling and suppression of stale readings after a new session without a position seed. A second standby restart confirmed position seeding (see below). These observations did not exercise the push-silence watchdog. | Unknown state codes, short status block; sequence logic and position tracking; one update per frame in receive order (first frame, frames awaiting another reply, buffered push after a reply); foreign-IMEI frames ignored; position forgotten when a session ends or the push deadline expires; late API 36 replies quarantined without restoring position or readings | In an owner-run observation of a natural push interruption on an open connection, verify that the watchdog discards the prior position and that standby keeps position, temperature and water level unknown until a fresh status establishes position. |
| FR-LIB-005 | Boil, stop, standby and standalone 4A acknowledged; three-minute countdown; boil refused off base; boil from standby (wake 41); stop queued behind an unanswered command sent and acknowledged; 3A stopped active keep-warm. HA showed Start keep-warm unavailable in ready and standby at 19 °C on 2026-12-13; no press was attempted. Owner-run protocol journal 2026-12-13 (session 3, UTC): boil to 65 °C without keep-warm (41, 39), ready at 65 °C; Start keep-warm with 3 min sent status request 36 (serial 8) at 21:33:32.401, received ready/65 °C at 21:33:33.387 and then sent 4A (serial 9) at 21:33:33.389, acknowledged 200; countdown 3 min; 3A (serial 10) at 21:34:01.912 acknowledged, ready. On 2026-12-16, a direct library call refused boil in standby after removal without sending 41 or 39 (see below). That refusal followed a confirmed off-base status, not an unknown position after push silence. | Duration validation, status guard rejections (standby, unknown or below 60 °C) and failures, no fallback on NACK; stop queued behind a closed session; boil refused by a push received after the status reply or by unknown position after push silence; a conflicting quarantined reply vetoes pending wake or heating writes without blocking Stop | In owner-run verification, confirm the updated library rejects a boil request while standby still has unknown position after a natural push interruption or recovery-triggered reconnect. Verify that neither API 41 nor API 39 was sent. The conflicting late-reply veto remains covered by loopback tests. |
| FR-LIB-006 | Discovery reply fields, base flag and raw level, unicast probe | Malformed replies, missing fields, other IMEI | — |
| FR-LIB-007 | Reachability check during reconfiguration | No bytes sent; reuse of a healthy session | — |
| FR-LIB-008 | Not applicable (calculation only) | Interpolation, clamping, extrapolation, storage | — |
| FR-LIB-009 | Pushed status in all observed states; connection loss after unplugging the base and reconnection; request timeout keeps the session and a queued stop is sent and acknowledged on it | Malformed status, 45 s watchdog, no command replay, release on exit, late reply discarded; only the observed push envelope rearms recovery in loopback tests | Observe read-only probe recovery and resumed pushes after a natural interruption |
| FR-LIB-010 | Setup by DNS name; wrong DNS name and IP address rejected on reconfiguration | IPv6, URLs and invalid IPv4 rejected; resolution at every connection | — |
| FR-LIB-011 | Real IMEI in the kettle's TCP frames (shown as serial number) | Missing or foreign IMEI, later frame with another IMEI | — |
| FR-LIB-012 | Owner-run HA status/control and name operations used the supported APIs; archived HA logs showed matching API/serial request-reply pairs for APIs 39, 3A, 41, 42 and 4A (OP-10). | Inspection confirms the client call sites use only APIs 33, 36, 39, 3A, 41, 42, 45 and 4A; encoder tests reject all other API codes, and discovery tests cover the probe. Forbidden and out-of-scope requests are not sent for live verification. | — |
| FR-LIB-013 | — | Inspection confirms TCP and unicast probes use the configured/resolved host, broadcast discovery uses its selected broadcast address, and the library has no built-in cloud endpoint; resolver and destination behavior are covered by tests. This is not a packet-capture claim and does not establish network isolation or control kettle traffic. | — |
| FR-LIB-014 | Not applicable: dangerous command must never be sent | Encoder rejects API 47, alternative hex spellings and arbitrary payloads; inspection confirms no client operation or override | None; no live test permitted |
| FR-LIB-015 | Not applicable: dangerous command must never be sent | Encoder rejects API 35, alternative hex spellings and arbitrary payloads; inspection confirms no client operation or override | None; no live test permitted |
| FR-LIB-016 | Not applicable: unsupported operations are excluded | Encoder rejects 46, 3F, 52, 53 and 3E, alternative hex spellings and arbitrary payloads; no client operation, override or re-pairing exception | None; local-only verification |
| FR-LIB-017 | Owner-run HA startup 2026-12-13, 19:52 CET: one empty API 33 request on the existing session, reply serial `2` matching the request, reply content redacted in Core logs. HA diagnostics reported MCU `1.2`, `2400 W` nominal and a redacted Wi-Fi name; the enabled Wi-Fi sensor had a value. Earlier manual diagnostic confirmed the `C8` reply and Wi-Fi name. | Standalone API 33 and public raw-return path, bad acknowledgements and malformed fields | — |
| FR-LIB-018 | Owner-run HA protocol journal 2026-12-13 (schema 1): capture start/stop, connection attempts, TCP connected, session ready/closed/failed, KeepConnect sent/echo, request sent/timeout, received API/serial/size/acknowledgement, every pushed status including unchanged repeats, malformed frame and status timeout events with UTC and monotonic timestamps and session numbers; a search found no IMEI, IP address, SSID, raw frame or response content. That journal predates the recovery probe events. | Queue overflow loss marker, passive attach/detach without added traffic or file I/O; probe send, completion, timeout and grace-expiry events in loopback tests, including the original probe timeout when configuration changes during the probe | During naturally occurring push interruptions on an open connection, collect owner-run journal evidence for `status_probe_sent` and its outcome (`status_probe_completed` with `reply` or `push_resumed`, or `status_probe_timeout`), and `status_probe_grace_expired` if the grace period expires. Check event order, session numbers, timestamps and absence of private fields. For a timeout, check that `timeout_s` reports the budget used when the probe started. Unobserved outcomes remain pending. |
| FR-LIB-019 | Owner-run HA rename and exact name read-back on 2026-12-13; private diagnostics also covered matching API/serial C8, hyphens, 32/33 ASCII bytes and 32 UTF-8 bytes | Public API validation, prefixes, serialized read-back, mismatches, wrong serial, no retry, privacy | — |
| FR-LIB-020 | Not applicable: excluded operations must never be sent | Encoder rejects every API outside the eight-code allowlist, including arbitrary payloads, aliases and unknown codes; no smart-config sender exists | None; local-only verification |
| NFR-PERF-002 | — | Request timeout bounds probe send and receive; reader expires after one push grace interval without a confirmed push; a caller shares one deadline across probe waiting, replacement and its own requests without cancelling an independent probe | Observe probe and grace timing during a natural interruption |

On 2026-12-16, the owner restarted the caller within 120 seconds of confirming
the kettle was seated. At 08:58:29 UTC, the read-only state was ready (code 3),
On base on, temperature 21 °C and water volume 0 mL. Because code 3 independently
establishes the position, this restart does not distinguish a restored seed
from a fresh status.

Later that day, without touching the kettle, the owner let it enter standby
(code 2) at 09:59:58 CET. At 10:02:07 CET it was still in standby with On base
on. The owner restarted the caller without moving the kettle or using its controls.
The startup log at 10:03:30 CET recorded standby (code 2), temperature 21 °C,
target 40 °C and raw level 0. The entities initialized at 10:03:34 CET in
standby with On base on, Connected on and water volume 0 mL. Unlike the
earlier code 3 observation, this startup status cannot establish position
on its own; it confirms that a short caller restart preserved the seated
position via the seed.

On 2026-12-16, the owner's direct library check on one persistent session
reported ready (code 3) at 11:26:45 UTC, off base (code 0) at 11:26:53 UTC
and standby (code 2) with `on_base=False` at 11:29:53 UTC without reseating.
The caller then invoked `async_boil(40)`. Only status request 36 was logged as
sent. At 11:29:54 UTC the library reported standby with `on_base=False` and
raised its local `AppKettleCommandRejectedError` (`Kettle is not on its base`,
no rejected API). Neither wake 41 nor boil 39 was sent.

The diagnostic printed `INCONCLUSIVE` because it expected a `Received API 36`
debug line. The library intentionally omits that line for status frames,
including on this path. The local refusal is reached only after the status
request returns a decoded status; a timeout, protocol error or device
rejection does not produce that refusal. The status and send logs plus the
local exception establish the required behavior without a raw reply capture.
