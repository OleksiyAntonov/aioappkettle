<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# aioappkettle — Design

| Item | Value |
| --- | --- |
| Document | Architecture and detailed design |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| Requirements | [requirements/index.md](requirements/index.md) |

## 1. Context

The AppKettle is a Wi-Fi kettle whose manufacturer no longer exists. It
offers an unauthenticated local protocol: TCP port 6002 for commands and
status, UDP port 15103 for discovery. `aioappkettle` implements this
protocol with asyncio and the Python standard library only. The
stakeholder needs and system safety requirements are owned by the system
repository ([ownership](requirements/index.md#ownership)).

## 2. Architecture

| Component | Responsibility | Requirements |
| --- | --- | --- |
| `aioappkettle.frame` | Wire-frame encode/decode/split | FR-LIB-001 |
| `aioappkettle.across` | Across frame build/parse, checksum, status block decoding | FR-LIB-002, FR-LIB-004, SR-002 |
| `aioappkettle.client` | Persistent single-reader TCP session, pushed status, locked requests, error mapping; standalone short exchanges | FR-LIB-002, FR-LIB-004, FR-LIB-005, FR-LIB-007, FR-LIB-009, FR-LIB-011, SR-002..005, SR-008, SR-013 |
| `aioappkettle.address` | Host validation and normalisation (IPv4 or DNS name) | FR-LIB-010 |
| `aioappkettle.discovery` | UDP broadcast and unicast probe (host name resolved per probe), reply parsing, `deviceStatus` base flag and raw level | FR-LIB-003, FR-LIB-006, FR-LIB-010, SR-012 |
| `aioappkettle.calibration` | `VolumeCalibration`: raw level to millilitres, storage format | FR-LIB-008 |
| `aioappkettle.models` | Frozen `KettleStatus` / `KettleInfo`; unknown = `None` | SR-006 |
| `aioappkettle/requirements.json` | Generated requirements manifest shipped in the package | — |

```mermaid
flowchart LR
    U["Caller (application)"]
    subgraph LIB["aioappkettle"]
        CL["AppKettleClient"]
        FR["frame.py"]
        AC["across.py"]
        DI["discovery.py"]
        CA["calibration.py"]
    end
    K["AppKettle kettle"]
    U --> CL
    U --> DI
    U --> CA
    CL --> FR
    CL --> AC
    CL -- "TCP 6002" --> K
    DI -- "UDP 15103" --> K
```

## 3. Protocol

The separate [protocol implementation profile](protocol.md) provides the
wire formats, evidence and security considerations in a specification style.

Protocol facts were re-implemented from the public documentation of the
MIT-licensed project Michael-Hutchinson/appkettle (README; discovery reply
layout from `src/discovery.ts`). No code was copied.
Projects without a license or under GPL were not used as code sources.

### 3.1 Wire frame (implemented)

`##00<2-hex-length><json>&&` with JSON
`{"app_cmd": "62", "imei": "<IMEI>", "SubDev": "", "data2": "<Across hex>"}`.
The length is the JSON byte length (maximum 255).

### 3.2 Across layer (implemented; live verification varies by API)

`AA | length (2 bytes) | prefix 0000 | message ID (6 bytes, zero) | serial |
API | retain 0000 | content | checksum`, written as uppercase hex in
`data2`. The length counts the bytes from the prefix up to and including the
checksum. Every
`0xAA` after the start byte is stuffed as `AA55`. The checksum is the sum of
the stuffed length and message bytes, XOR `0xFF`, lowest byte, stuffed as
well. Replies arrive in `data3`; the first content byte `C8` acknowledges a
command. The reply checksum is not verified (OP-1).

A session opens one TCP connection, sends `##000bKeepConnect&&` and waits for
the first decodable Across frame before sending requests (assumption from the
reference, OP-1). Requests used:

| API | Meaning | Content |
| --- | --- | --- |
| 33 | Read device information | none |
| 36 | Read status | none |
| 41 | Wake from standby | none |
| 39 | Boil | `00`, target °C, keep-warm minutes, `00`, `00` |
| 3A | Stop | none |
| 42 | Standby | none |
| 45 | Set literal kettle name | `04`, UTF-8 byte length, name; prefix `0100` |
| 4A | Start keep-warm | one byte, duration in minutes (1–30) |

The [AppKettle Revival protocol](https://github.com/narthexfire/appkettle-revival/blob/main/docs/protocol.md)
reports 4A working on one kettle. The owner's kettle also acknowledged 4A
and started a three-minute keep-warm cycle. Start checks status before 4A,
without automatic wake or fallback;
`async_stop` uses 3A for both heating and keep-warm. The former 3B and 3C
mappings are deprecated and not implemented. The profile also keeps the
brew-type, brew-time and delay bytes of API 39 at zero; it exposes no schedule
or delayed-boil control because synchronization with the kettle's clock is
unconfirmed.

API 33 is an explicit request. The library can return raw content including
the acknowledgement, or decode the observed length-prefixed Wi-Fi name, MCU
version and decimal nominal power after skipping unknown fields. The watts
interpretation matches the owner-confirmed rating on one kettle; it is not
an instantaneous measurement. The fourth field and Wi-Fi version remain
unverified. Its content can include network information and
is not written to debug logs. The
[third-party protocol](https://github.com/narthexfire/appkettle-revival/blob/main/docs/protocol.md#11-untested-and-forbidden-commands-from-the-vendor-app)
describes the request as read-only and reports the kinds of fields, but does
not document their byte layout.

Status block (after an optional leading `C8`): pad, state, keep-warm
remaining seconds (2 bytes), temperature, target temperature, raw water level
(2 bytes, same scale as the discovery level), pad (2 bytes). States: 0 off
base, 1 needs re-seat (after switching the base on, until the kettle is
lifted and set back, OP-9), 2 standby, 3 ready, 4 heating, 5 keep warm,
anything else unknown; the raw state code is kept. Off the base,
temperature and level are reported as unknown. In needs re-seat, the
temperature remains available but the potentially unreliable level is hidden.

### 3.3 Discovery (implemented, layout observed)

The probe `Probe#YYYY-MM-DD-HH-MM-SS-1` goes to UDP 15103, either as a
broadcast (`async_discover`) or to one configured kettle
(`async_probe_host`). A capture on one kettle (firmware 0.4.9, 2026-12-11)
confirmed the reference layout. The reply is ASCII text separated by `#`
with at least seven fields, for example (identifiers replaced):

```text
GD0-00000-abcd#123456##0.4.9#&&1#0000#{"devRouter":"example-net","AP_ssid":"AK_Example","serialNumber":"0","power":"2400","deviceStatus":"00020000006400000000"}
```

| Field | Meaning |
| --- | --- |
| 0 | Device identifier, the protocol's `imei` (observed `GD0-NNNNN-xxxx`, not a numeric GSM IMEI; `xxxx` matched the last two MAC bytes) |
| 1, 2, 4, 5 | Unknown; not decoded |
| 3 | Firmware version |
| 6 onwards | JSON: `devRouter` (joined Wi-Fi network), `AP_ssid` (the kettle's own access point name), `serialNumber` (`"0"`), `power` (probably rated watts), `deviceStatus` (20 hex digits, meaning open) |

`parse_discovery_reply` decodes fields 0 and 3, takes the Wi-Fi network name
from `devRouter` and keeps the JSON object unchanged; anything else is
rejected with `AppKettleProtocolError`, and empty fields become `None`
(FR-LIB-006, SR-006). Field 0 must be a non-empty printable ASCII token
without spaces.

The kettle answers every probe, unicast or broadcast, with a broadcast from
port 15103 to port 15103 of its own subnet, about 0.2 to 0.5 s later. Both
`async_discover` and `async_probe_host` therefore bind port 15103 and return
no result when it is busy; an ephemeral port would never receive the reply.
Without a UDP broadcast relay, replies only arrive when the caller is in the
kettle's broadcast domain ([constraints](requirements/constraints.md)). A process-wide
lock allows only one probe at a time, and the sockets ignore probe datagrams;
the unicast probe
also accepts only datagrams from the probed host.
`AppKettleClient.async_get_info` rejects replies whose IMEI differs from the
configured one.

Captures of one kettle (firmware 0.4.9, 2026-12-11) suggest the following
`deviceStatus` byte layout (bytes 0-based). These are hypotheses, not verified
meanings. Only the base flag (byte 1 non-zero) and the raw level (bytes 6–7)
are decoded (FR-LIB-006), and the level is meant to be used only through a
user calibration (`VolumeCalibration`, FR-LIB-008):

| Byte | Observed values | Hypothesis |
| --- | --- | --- |
| 0, 2–3 | always 0 | unknown |
| 1 | 0 off base, 2 briefly after start, 4 heating, 3 on base otherwise | state |
| 4 | 16 idle, rising 25 → 100 while heating | current temperature °C |
| 5 | always 100 | target temperature °C |
| 6–7 | 0 off base, 836 at 1000 ml, 1290 at 1500 ml | raw water level |
| 8–9 | always 0 | unknown; possibly keep-warm time |

The owner confirmed the temperatures and the 100 °C target. Bytes 6–7
(big-endian) stayed constant during a full boil and were 0 off base. With the
owner's measured 1000 ml and 1500 ml they rise about 0.91 per ml, so they track
the water level but are not millilitres; a third known volume is needed to
check linearity before converting. The 1500 ml replies still carried the
label `known-1000ml`; they are assigned to 1500 ml only by the owner's
annotation and their later time, so a correctly labelled re-capture should
confirm that point. Earlier readings (422, 550–560, 683–690)
were taken without measuring the water. Byte 1 changed 2 → 4 → 3 during a boil
with keep-warm requested on the base; after reaching 100 °C the kettle
reported 3 (as idle) with bytes 8–9 still 0, and the base showed no keep-warm
indication. Whether keep-warm was active and how it is reported remain unknown
(OP-2).

The owner runs the system repository's `scripts/capture_discovery.py`
(SR-009); it sends only the probe (SR-012), masks identifiers by default and
prints one JSON line per reply, labelled with the kettle state. The reply
contains no MAC address, and `serialNumber` was `"0"` (OP-7).

The kettle sends no unsolicited discovery replies: in the captures a reply
followed each probe only. TCP status, however, is pushed on an open session
(OP-8). The owner runs the system repository's
`scripts/capture_session.py` with every other controller disconnected
(single client, SR-009). It sends only `KeepConnect` and, unless `--no-status` is
given, one status request (API 36, SR-012), then listens and prints every
received frame with its time since connecting and the decoded status. The
owner operates the kettle by hand during the capture.

Capture of 2026-12-11 (label `boil`, firmware 0.4.9, owner started the boil
by hand): while the session stayed open, the kettle pushed an API 36 status
frame about once per second (0.8–1.0 s apart, at least 66 s after
connecting) without further requests. Each frame used `wifi_cmd` `62`
instead of `app_cmd`, added `suc` `00` and a constant `seq`, and carried a
kettle-side serial incremented by one per frame (156 → 174). The Across
prefix was `03 00`, the content the 11-byte status block with leading `C8`.
The pushed status tracked the water temperature (34 → 40 °C) and the state
change heating → ready. The reply checksum equals `checksum()` over the
stuffed bytes, including a frame where serial `AA` was stuffed to `AA 55`.

A second capture (`boil-60`, 2026-12-11, CET) lasted 300.01 seconds with
121 received frames and ended at the script's timeout, not remote EOF.
Heating status rose from 43 to 60 °C; at elapsed 72.32 s it became ready.
Off-base status appeared at 87.37 s and ready returned at 110.29 s.
Pushed status continued in both states, and standby appeared at 290.53 s.
Updates were commonly about 1 s apart while readings changed and about
15.03 s apart during stable idle periods; the capture does not establish a
guaranteed cadence or maximum session lifetime. Keep-warm was not observed.
The owner selected a persistent connection. The library implements it with
a 45 s valid-status watchdog (§4), leaving margin above the observed idle
interval. The persistent session was confirmed through the consuming
application (see the [live verification record](#live-verification-record));
longer session lifetime and behaviour with another controller remain
unknown (OP-8).

## 4. Sessions and identity

**Standalone exchanges.** Without `async_connect`, every call opens one TCP
connection, sends `KeepConnect`, waits for the first decodable Across frame,
runs its requests under the client lock and closes the socket.

**Persistent session (FR-LIB-009).** `async_connect(on_status,
on_disconnect)` opens one session; repeated connects reuse it. `_PushSession`
owns the only reader: it passes every valid API 36 block to `on_status` and
separately resolves the current request's future when the API matches.
Kettle-side push serials are independent of request serials, so replies are
matched by API, not serial. A status push can satisfy a status read but never
a command acknowledgement. On EOF, socket or protocol failure, request
cancellation, or 45 seconds without valid status, the session is
invalidated and `on_disconnect` is called once. Only valid status resets the
watchdog. A request timeout fails only that request while status still
arrives: the session remembers the unanswered API code and discards its late
reply. Because reply serials do not identify the request, the same command is
never sent again on that session; sending it again opens a new session.
Reconnection is the caller's task; the library never replays commands.
`async_disconnect` and context exit release the reader and socket.

**Identity (FR-LIB-011, SR-013).** Every `_Session` records the IMEI
reported in each frame; the request contains none, so it is not an echo.
When the first Across frame after `KeepConnect` reports another IMEI or
none, `async_ready` raises `AppKettleIdentityError` before any request is
written; a later frame with another IMEI ends the persistent session.
`async_read_imei` sends only `KeepConnect`, works across routed segments and
reuses a connected persistent session.

**Commands (FR-LIB-005).** Boil validates its ranges before connecting
(SR-008), reads the status in the same session, refuses off the base, wakes
the kettle (API 41) unless it is heating or keeping warm and then sends
API 39. A NACK raises `AppKettleCommandRejectedError` with the API name and
raw reply content, without discarding a healthy session. Standalone keep-warm
requests status in the same locked session, refuses standby or an unknown or
sub-60 °C temperature with a machine-readable rejection reason, and otherwise
sends 4A without waking or fallback. A status failure prevents the command.
The first matching status can be a push and the check is not atomic with device
execution. This does not affect keep-warm requested as part of boil. A timeout
keeps a session that still receives status, so a stop queued behind an
unanswered command is sent at once; cancellation closes the session. A command
queued while the session closes is sent once on a new session, never after it was
sent (SR-004). Stop has no state precondition (SR-003).

**Addresses (FR-LIB-010).** `asyncio.open_connection` resolves a DNS name on
every connection and the unicast probe resolves it (IPv4 only) before
sending, so a DNS change applies at the next reconnect. `remote_address`
exposes the IP address of the current persistent session.

## 5. Concurrency and resource policy

- The kettle serves a single TCP client. `AppKettleClient` serialises
  requests with an `asyncio.Lock` and uses at most one connection (SR-005).
  `async_check_connection` returns the connection time of a healthy
  persistent session instead of opening a second socket (FR-LIB-007).
- Handshakes and whole request sequences are bounded by `asyncio.timeout`
  (default 10 s); the reader uses a separate 45 s valid-status deadline
  (NFR-PERF-002). It buffers at most 64 KiB of incomplete framing.
- A process-wide lock allows one discovery probe at a time.

## 6. Error handling

**Outgoing API allowlist (FR-LIB-014..016, FR-LIB-020).** `build_across`
encodes only the APIs in `Api` (`33`, `36`, `39`, `3A`, `41`, `42`, `45`,
`4A`). Every other numeric code is rejected with
`AppKettleNotSupportedError`, including `35`/`47` (never send), `46`/`3F`/
`52`/`53`/`3E` (avoid), deprecated `3B`/`3C`, out-of-scope `31`, `3D`,
`43`/`44`, `48`/`49`, and unknown codes. Wi-Fi smart-config on UDP 15100 is
also out of scope and has no sender. Schedule commands are excluded because
the library cannot confirm time synchronization with the kettle. This
implements the [reference policy](unsupported-commands.md) at the request
encoder boundary. It does not prevent consumers from manually constructing
their own protocol packets or raw JSON. No factory-reset operation is
implemented.

| Exception | Raised when |
| --- | --- |
| `AppKettleError` | Base class of all library errors. |
| `AppKettleConnectionError` | The kettle cannot be reached or the connection was lost. |
| `AppKettleTimeoutError` | A handshake or request sequence exceeded its timeout (subclass of the connection error). |
| `AppKettleProtocolError` | Received data does not match the protocol. |
| `AppKettleIdentityError` | The device reported another IMEI or none (subclass of the protocol error; carries the reported IMEI). |
| `AppKettleCommandRejectedError` | A safety check (for example off base) or the kettle refused a command. Local keep-warm state/temperature rejections carry a `reason`; kettle NACKs may carry the API and raw reply. |
| `AppKettleNotSupportedError` | The operation is deliberately not implemented ([unsupported commands](unsupported-commands.md)). |

Invalid command ranges raise `AppKettleCommandRejectedError` before network
traffic. Invalid host names and calibration data raise `ValueError`. The
library never retries a command (SR-004).

## 7. Data model

`KettleStatus`: `state` (`KettleState`: off_base, needs_reseat, standby,
ready, heating, keep_warm, unknown), `state_code` (raw), `temperature_c`,
`target_temperature_c`, `water_level_raw` (uncalibrated, not millilitres)
and `keep_warm_remaining_min`; each is `None` when unknown (SR-006).

`KettleInfo`: `imei`, `host` (reply source), `firmware_version`, `wifi_ssid`,
`on_base`, `water_level_raw` and `details` (the decoded JSON object).
`KettleDeviceInfo` contains the API 33 `wifi_ssid`, `mcu_version` and
`rated_power_w`.

`VolumeCalibration` stores at least two `[raw, ml]` points that strictly
increase in both values (FR-LIB-008).

## 8. Dependencies

### Optional passive protocol observations

FR-LIB-018 adds a `ProtocolEvent` model and a detachable queue on the existing
client. No listener is present by default, and the library performs no file
I/O. Events carry UTC and monotonic time plus a persistent-session number.
They contain selected API/serial/acknowledgement metadata and all decoded
push statuses, including unchanged repeats, but no addresses, IMEI, SSID,
raw frames or response content. This is a library-level observation surface,
not a new request or heartbeat mechanism.

Queue insertion never awaits. A full queue replaces its oldest record and
the incoming record with an explicit loss marker and logs an error; the
consumer must treat that capture as incomplete. The integration owns file
rotation, opt-in persistence and capture IDs across restarts. The existing
single-reader dispatch, 45-second status watchdog and command behavior are
unchanged. Synthetic tests verify traffic preservation, privacy, repeated
statuses, timeout/closure observations and overflow; owner-run journal
verification is pending.

- **Runtime:** Python 3.14 standard library only.
- **Development tools:** ruff (MIT), mypy (MIT), pytest (MIT),
  pytest-asyncio (Apache-2.0), pytest-cov (MIT), pytest-socket (MIT),
  hatchling (MIT), Sphinx (BSD), markdownlint-cli2 (MIT, run with `npx`).
  REUSE (GPL-3.0 and others) is only run as a separate tool and is never
  distributed or imported.

## 9. Verification strategy

| Level | Means |
| --- | --- |
| Unit | pytest, loopback TCP server, mocked UDP transport; pytest-socket blocks all other sockets (SR-009) |
| Static | ruff, markdownlint, strict mypy, REUSE lint, traceability check |
| System | Through a consuming application, manual tests against a real kettle only with owner approval (SR-009) |

Coverage threshold: 95 %.

### Live verification record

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
fifth matches the owner's 2400 W nominal rating. The Wi-Fi version, other
fields and the new library implementation are not verified.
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
are unchanged. The application name API and the HA text entity still require
owner-run live verification; private diagnostic evidence is not that test.

After these checks, a separate owner-run write restored the selected original
unprefixed ASCII AP name with a matching `C8` and exact discovery read-back.
The vendor app and restart persistence were not checked in this series.
No further boundary writes are needed for the selected application policy.

| Requirement | Confirmed on the kettle | Verified by tests only | Pending live check |
| --- | --- | --- | --- |
| FR-LIB-001 | Wire frames in both directions | Malformed frames | — |
| FR-LIB-002 | `KeepConnect`, first frame without a request, `app_cmd` 62 requests answered with the same API, reply checksum, persistent session reuse | Serial number wrap-around, timeouts and error mapping | — |
| FR-LIB-003 | Broadcast probe and replies (kettle pick list during setup) | — | — |
| FR-LIB-004 | Standby, ready, heating, off base and needs re-seat states; temperature and target; readings hidden off base; level hidden in needs re-seat; keep-warm countdown observed | Unknown state codes, short status block | — |
| FR-LIB-005 | Boil, stop, standby and standalone 4A acknowledged; three-minute countdown; boil refused off base; boil from standby (wake 41); stop queued behind an unanswered command sent and acknowledged; 3A stopped active keep-warm. HA showed Start keep-warm unavailable in ready and standby at 19 °C on 2026-12-13; no press was attempted. Owner-run protocol journal 2026-12-13 (session 3, UTC): boil to 65 °C without keep-warm (41, 39), ready at 65 °C; Start keep-warm with 3 min sent status request 36 (serial 8) at 21:33:32.401, received ready/65 °C at 21:33:33.387 and then sent 4A (serial 9) at 21:33:33.389, acknowledged 200; countdown 3 min; 3A (serial 10) at 21:34:01.912 acknowledged, ready. | Duration validation, status guard rejections (standby, unknown or below 60 °C) and failures, no fallback on NACK; stop queued behind a closed session, late replies | — |
| FR-LIB-006 | Discovery reply fields, base flag and raw level, unicast probe | Malformed replies, missing fields, other IMEI | — |
| FR-LIB-007 | Reachability check during reconfiguration | No bytes sent; reuse of a healthy session | — |
| FR-LIB-008 | Not applicable (calculation only) | Interpolation, clamping, extrapolation, storage | — |
| FR-LIB-009 | Pushed status in all observed states; connection loss after unplugging the base and reconnection; request timeout keeps the session and a queued stop is sent and acknowledged on it | Malformed status, 45 s watchdog, no command replay, release on exit, late reply discarded | — |
| FR-LIB-010 | Setup by DNS name; wrong DNS name and IP address rejected on reconfiguration | IPv6, URLs and invalid IPv4 rejected; resolution at every connection | — |
| FR-LIB-011 | Real IMEI in the kettle's TCP frames (shown as serial number) | Missing or foreign IMEI, later frame with another IMEI | — |
| FR-LIB-012 | Owner-run HA status/control and name operations used the supported APIs; archived HA logs showed matching API/serial request-reply pairs for APIs 39, 3A, 41, 42 and 4A (OP-10). | Inspection confirms the client call sites use only APIs 33, 36, 39, 3A, 41, 42, 45 and 4A; encoder tests reject all other API codes, and discovery tests cover the probe. Forbidden and out-of-scope requests are not sent for live verification. | — |
| FR-LIB-013 | — | Inspection confirms TCP and unicast probes use the configured/resolved host, broadcast discovery uses its selected broadcast address, and the library has no built-in cloud endpoint; resolver and destination behavior are covered by tests. This is not a packet-capture claim and does not establish network isolation or control kettle traffic. | — |
| FR-LIB-014 | Not applicable: dangerous command must never be sent | Encoder rejects API 47, alternative hex spellings and arbitrary payloads; inspection confirms no client operation or override | None; no live test permitted |
| FR-LIB-015 | Not applicable: dangerous command must never be sent | Encoder rejects API 35, alternative hex spellings and arbitrary payloads; inspection confirms no client operation or override | None; no live test permitted |
| FR-LIB-016 | Not applicable: unsupported operations are excluded | Encoder rejects 46, 3F, 52, 53 and 3E, alternative hex spellings and arbitrary payloads; no client operation, override or re-pairing exception | None; local-only verification |
| FR-LIB-017 | Owner-run HA startup 2026-12-13, 19:52 CET: one empty API 33 request on the existing session, reply serial `2` matching the request, reply content redacted in Core logs. HA diagnostics reported MCU `1.2`, `2400 W` nominal and a redacted Wi-Fi name; the enabled Wi-Fi sensor had a value. Earlier manual diagnostic confirmed the `C8` reply and Wi-Fi name. | Standalone API 33 and public raw-return path, bad acknowledgements and malformed fields | — |
| FR-LIB-018 | Owner-run HA protocol journal 2026-12-13 (schema 1): capture start/stop, connection attempts, TCP connected, session ready/closed/failed, KeepConnect sent/echo, request sent/timeout, received API/serial/size/acknowledgement, every pushed status including unchanged repeats, malformed frame and status timeout events with UTC and monotonic timestamps and session numbers; a search found no IMEI, IP address, SSID, raw frame or response content. | Queue overflow loss marker, passive attach/detach without added traffic or file I/O | — |
| FR-LIB-019 | Owner-run HA rename and exact name read-back on 2026-12-13; private diagnostics also covered matching API/serial C8, hyphens, 32/33 ASCII bytes and 32 UTF-8 bytes | Public API validation, prefixes, serialized read-back, mismatches, wrong serial, no retry, privacy | — |
| FR-LIB-020 | Not applicable: excluded operations must never be sent | Encoder rejects every API outside the eight-code allowlist, including arbitrary payloads, aliases and unknown codes; no smart-config sender exists | None; local-only verification |
| NFR-PERF-002 | — | 10 s request timeout, 45 s reader expiry | — |

## Open points

Open points keep the IDs of the system design, which tracks all of
them; only those affecting the library are listed here.

| ID | Topic | Blocks |
| --- | --- | --- |
| OP-1 | Across layer implemented from the references. Wake 41, boil 39 and start keep-warm 4A were acknowledged; the keep-warm countdown and stop 3A during keep-warm were observed on the owner's kettle. The removed 3B/3C commands went unanswered. | FR-LIB-004, FR-LIB-005 |
| OP-2 | Meaning of `deviceStatus` and the unknown reply fields; the library decodes only the observed base flag and raw level | — |
| OP-3 | Case of the hexadecimal frame length (lowercase assumed) | FR-LIB-001 |
| OP-8 | Persistent session confirmed 2026-12-11 (push, connection loss and reconnection); longer session lifetime, keep-warm push and contention with another controller are still unknown | — |
| OP-9 | State code 1 after switching the base on, until the kettle is lifted and set back, is `needs_reseat`. Temperature remains available but its accuracy is unverified; the raw level is hidden after differing before and after reseating. Hiding and recovery were verified on the owner's kettle. | FR-LIB-004 |
| OP-10 | Archived HA Core logs, 2026-12-12 22:18 to 2026-12-13 00:57 CET: matching API and serial in 32 request/reply pairs (`39`: 8; `3A`: 4; `41`: 9; `42`: 2; `4A`: 9, including a `00` rejection). No mismatch in this sample from one kettle. Correlation is unchanged; in particular, API 36 can be unsolicited. | FR-LIB-009 |
| OP-11 | The owner's 2026-12-11 discovery captures show zero-based field 3 `0.4.9` and field 4 `&&1`. The 2026-12-13 HA read reports MCU `1.2` via API 33, separately from registry firmware `0.4.9`. Field 4 is not the literal API 33 version on this kettle; its meaning remains unknown. | FR-LIB-006, FR-LIB-017 |
| OP-12 | The vendor app's discovery suffix is reported as weekday `W`, while this client sends `-1` and other reference clients send `-2`. Owner-kettle replies have been observed for `-1`; do not change the probe without new evidence. | FR-LIB-003 |
| OP-13 | In 18 distinct archived API 36 frames (2026-12-11 18:08:54–18:09:13 CET), raw content offset 1 (immediately following `C8`) was `00` during heating and ready. This is consistent with, but does not establish, the reported normal-mode meaning. Other mode values remain unverified; no schedule APIs were sent for this check. | FR-LIB-004 |
| OP-14 | Six archived initial API A4 frames from 2026-12-13 began with `41`, `4B`, `80`, `9F`, `D3` and `F7`. The first byte is not a fixed `C8`. The remaining layout is unverified, so A4 remains an identity frame, not a status source. | FR-LIB-006 |
