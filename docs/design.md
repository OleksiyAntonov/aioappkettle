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
| `aioappkettle.client` | Persistent single-reader TCP session, pushed status, confirmed base-position context across standby, locked requests, error mapping; standalone short exchanges | FR-LIB-002, FR-LIB-004, FR-LIB-005, FR-LIB-007, FR-LIB-009, FR-LIB-011, SR-002..005, SR-008, SR-013 |
| `aioappkettle.address` | Host validation and normalisation (IPv4 or DNS name) | FR-LIB-010 |
| `aioappkettle.discovery` | UDP broadcast and unicast probe (host name resolved per probe), reply parsing, `deviceStatus` base flag and raw level | FR-LIB-003, FR-LIB-006, FR-LIB-010, SR-012 |
| `aioappkettle.calibration` | `VolumeCalibration`: raw level to millilitres, storage format | FR-LIB-008 |
| `aioappkettle.models` | Frozen `KettleStatus` / `KettleInfo`; unknown = `None` | SR-006 |
| `aioappkettle/requirements.json` | Generated requirements manifest shipped in the package | — |

The direct UDP path below assumes that the caller and kettle share a
broadcast domain. TCP can also cross routed network segments.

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

### Separate network segments

The caller initiates TCP 6002 through a router or firewall. With that
connection and its return traffic allowed, identity checks, pushed status,
commands and API 33 device information work across segments; the kettle
does not initiate a separate connection to the caller.

```{mermaid} diagrams/routed-segments.mmd
```

Source: [diagrams/routed-segments.mmd](diagrams/routed-segments.mmd).

The UDP path is shown only to explain the limitation: even if the firewall
allows a unicast probe to reach the kettle, its UDP 15103 reply is broadcast
within the kettle's own subnet and normally is not routed back.
`async_discover`, `async_probe_host` and `async_get_info` therefore cannot
be relied on across segments. `async_set_name` also needs that reply to
confirm its TCP write; the name may change without being verified.
Fresh water-level calibration readings require discovery replies, while
conversion with already stored calibration points is local.

Use the same broadcast domain for discovery-dependent operations. A UDP
broadcast relay or proxy is a possible exception, but none has been tested.
The library does not configure routing, firewall rules or relays, and the
kettle needs no internet access. See
[Network segments](requirements/constraints.md#network-segments) and
[Discovery](protocol.md#discovery) for the transport contract.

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
anything else unknown; the raw state code is kept. Code 2 does not establish
base position by itself. The client remembers the last confirmed position
across standby: after code 0, code 2 retains off-base position and hides
temperature and level; a seated state (codes 1, 3, 4 or 5) restores on-base
position. A caller can seed the position with `AppKettleClient(on_base=...)`,
for example after a restart; the seed is treated like a confirmed position
until a status establishes one. With no
preceding or seeded position, standby position and its measurements remain
unknown. Each accepted status frame is decoded once, in receive order, by the session
reader, whichever exchange consumes it: the first frame after `KeepConnect`,
frames skipped while awaiting another reply and pushed frames all count, and
a persistent request reuses the reader's decoded status. Frames from another
kettle (an unverified IMEI read) never change position. The position is
kept for the client's lifetime across standalone exchanges, session loss,
push deadlines and reconnects. A standby kettle is rarely moved, and lifting
it or re-powering the base reports codes 0 or 1 that replace the position;
forgetting it after a short connection loss hid all readings until the
kettle was re-seated (owner decision). Unknown state codes do not
change the last confirmed position, but their measurements remain unknown.
In needs re-seat, the temperature remains available but the potentially
unreliable level is hidden.

### 3.3 Discovery (implemented, layout observed)

The probe `Probe#YYYY-MM-DD-HH-MM-SS-1` goes to UDP 15103, either as a
broadcast (`async_discover`) or to one configured kettle
(`async_probe_host`). A capture on one kettle (firmware 0.4.9)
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

Captures of one kettle (firmware 0.4.9) suggest the following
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

A capture (label `boil`, firmware 0.4.9, owner started the boil
by hand): while the session stayed open, the kettle pushed an API 36 status
frame about once per second (0.8–1.0 s apart, at least 66 s after
connecting) without further requests. Each frame used `wifi_cmd` `62`
instead of `app_cmd`, added `suc` `00` and a constant `seq`, and carried a
kettle-side serial incremented by one per frame (156 → 174). The Across
prefix was `03 00`, the content the 11-byte status block with leading `C8`.
The pushed status tracked the water temperature (34 → 40 °C) and the state
change heating → ready. The reply checksum equals `checksum()` over the
stuffed bytes, including a frame where serial `AA` was stuffed to `AA 55`.

A second capture (`boil-60`) lasted 300.01 seconds with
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
application (see the [live verification record](live-verification.md));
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
Kettle-side push serials are independent of request serials, so command
replies are matched by API, not serial. A status push can satisfy a status
read but never a command acknowledgement. After 45 seconds without a valid
push, the reader sends one read-only API 36 probe on the same connection.
The request timeout covers the send (including transport drain) and response
wait. The probe takes its timeout from the client when it starts; its timeout
event reports that same value even if the setting changes while it runs.
A valid status that cannot be identified as a push grants one 45-second
push grace period, regardless of its serial. Only an identity-validated
`wifi_cmd` `62` status without `app_cmd` resets the silence deadline,
including during the probe or behind a buffered command reply. An explicit
status reply neither extends the grace period nor restores the probe budget.
A push does not authorize another probe on a connection with a possible
late API 36 reply. The session remembers each outstanding API 36 request
serial; an identity-validated API 36 frame carrying that serial within
90 s clears it (OP-15). A pushed one updates status as usual; a non-push one
is still discarded. A later match is ignored and journaled, because the
kettle's push counter cycles through all serials. A coincidental match
within the window can still clear it early; the consequence is a possibly
earlier probe, not a status from a stale reply.
If the probe or the grace period expires, the session is invalidated.
The reader never waits for the client lock. An idle TCP session can probe
while UDP discovery or rename read-back holds that lock. A TCP request
already awaiting a reply (including an outstanding late reply) prevents a
probe on that deadline. New exchanges wait for the bounded probe to finish
before sending, so their replies are not consumed by the probe. After the
client lock is acquired, probe waiting, connection preparation and all
requests in the operation share one timeout (NFR-PERF-002). Expiry while
waiting leaves the independently bounded probe running. If the probe closes
the session, a command queued while connected may open a new session before
its first send, using the remaining time.
On the push deadline the reader clears the session's latest status before
probing; the client keeps the remembered base position.
If a push completes the probe or an explicit API 36 read, or if an explicit
read times out, only pushes may update the old connection's status. The
next explicit API 36 exchange reconnects first. A successful replacement
is silent; failure or cancellation notifies `on_disconnect`. Queued
requests check the current session after acquiring the lock, even if they
were queued while a replacement was opening. If that replacement completed
its handshake but its session then failed, a waiting command may reconnect
before its first send. A command started after disconnection does not
reconnect implicitly.
After the handshake, unattributed API 36 frames cannot satisfy a read.
Quarantine starts as soon as the reader sees cancellation of a status waiter
or its sending task, including while transport drain is still blocked.
A quarantined reply can never
update status. If it disagrees with the accepted base position, state or
keep-warm temperature eligibility, or cannot be decoded, it vetoes pending
wake or heating writes on that connection. Stop is not vetoed.
Another watchdog deadline closes the old connection
rather than adding a second ambiguous API 36 request. Other commands,
including Stop, may still use the connection while pushes continue. On EOF,
socket or protocol failure, or caller cancellation (including while waiting
for a probe), the session is also
invalidated and `on_disconnect` is called once. A request timeout fails only
that request while status still arrives: the session remembers the unanswered
API code and discards its late reply. Because reply serials do not identify
the request, the same command is never sent again on that session; sending it
again opens a new session.
An external session failure cancels the reader before `on_disconnect`, so
buffered pushes cannot restore state or arrive after the disconnect callback.
When a request waiter expires while the reader is yielding to transport
callbacks, the reader leaves buffered replies for its next dispatch iteration.
Reconnection is the caller's task; the library never replays commands.
`async_disconnect` and context exit release the reader and socket.

**Identity (FR-LIB-011, SR-013).** Every `_Session` records the IMEI
reported in each frame; the request contains none, so it is not an echo.
When the first Across frame after `KeepConnect` reports another IMEI or
none, `async_ready` raises `AppKettleIdentityError` before any request is
written; a later frame with another IMEI ends the persistent session.
Persistent `wifi_cmd` 62 status pushes may omit the IMEI only after that
session has passed its initial identity check; an empty IMEI is not trusted.
`async_read_imei` sends only `KeepConnect`, works across routed segments and
reuses a connected persistent session.

**Commands (FR-LIB-005).** Boil validates its ranges before connecting
(SR-008), reads the status in the same session (a live persistent session
uses its newest pushed status without sending API 36, so a possible late
status reply does not force a session replacement that a sleeping base may
not answer in time), refuses only an explicit
off-base position according to the newest status already received in the
session (frames buffered with the reply or pushed after it included), wakes
the kettle (API 41) unless it is heating or keeping warm, checks again after
the wake reply and then sends API 39. An unknown position does not block
boiling; the kettle itself refuses to heat without a seated jug. If the
kettle rejects API 39, boil sends API 41 once more, repeats the off-base
check and sends API 39 one more time; a second rejection is raised. A NACK
means the command was not executed, so this cannot double a boil (SR-004);
timeouts and local refusals are never retried. Keep-warm checks the same newest
status. A NACK raises `AppKettleCommandRejectedError` with the API name and
raw reply content, without discarding a healthy session. Standalone keep-warm
checks status in the same locked session (in a live persistent session, the
newest pushed status without sending API 36, as for boil; otherwise, or when
a replacement session has no status yet, an API 36 read), refuses standby or
an unknown or
sub-60 °C temperature with a machine-readable rejection reason, and otherwise
sends 4A without waking or fallback. A status failure prevents the command.
The persistent listener applies complete status frames already buffered behind
a matching response before releasing its waiter, so command preconditions do
not race a separately delivered removal push. Standalone exchanges also drain
buffered status frames after a negative acknowledgement before raising the
command rejection. If parsing a buffered status fails after a NACK, the caller
still receives the known command rejection; persistent sessions also fail and
report the protocol error through `on_disconnect`.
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
- Handshakes, whole request sequences and a silent-session status probe are
  bounded by `asyncio.timeout` (default 10 s); the reader uses a separate
  45 s push deadline and one post-probe push grace period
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
library never retries a command (SR-004), except the single wake-and-retry
after a rejected boil (FR-LIB-005).

## 7. Data model

`KettleStatus`: `state` (`KettleState`: off_base, needs_reseat, standby,
ready, heating, keep_warm, unknown), `state_code` (raw), `temperature_c`,
`target_temperature_c`, `water_level_raw` (uncalibrated, not millilitres)
`keep_warm_remaining_min` and the reported seconds `keep_warm_remaining_s`;
each is `None` when unknown (SR-006).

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
single-reader dispatch, 45-second status watchdog and command behavior remain;
a single read-only status probe runs only after a watchdog
timeout. Synthetic tests verify traffic preservation, privacy, repeated
statuses, probe outcomes, timeout/closure observations and overflow; owner-run
journal verification is pending.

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

Owner-run checks on a real kettle, with the evidence, test-only parts
and pending checks per requirement, are kept in the separate
[live verification record](live-verification.md).

## Open points

Open points keep the IDs of the system design, which tracks all of
them; only those affecting the library are listed here.

| ID | Topic | Blocks |
| --- | --- | --- |
| OP-1 | Across layer implemented from the references. Wake 41, boil 39 and start keep-warm 4A were acknowledged; the keep-warm countdown and stop 3A during keep-warm were observed on the owner's kettle. The removed 3B/3C commands went unanswered. | FR-LIB-004, FR-LIB-005 |
| OP-2 | Meaning of `deviceStatus` and unknown reply fields. API 36 code 2 does not independently establish base position; after client startup, a first status of code 2 leaves position and readings unknown until another state confirms it. | FR-LIB-004 |
| OP-3 | Case of the hexadecimal frame length (lowercase assumed) | FR-LIB-001 |
| OP-8 | Persistent session confirmed on the owner's kettle (push, connection loss and reconnection); longer session lifetime, keep-warm push and contention with another controller are still unknown | — |
| OP-9 | State code 1 after switching the base on, until the kettle is lifted and set back, is `needs_reseat`. Temperature remains available but its accuracy is unverified; the raw level is hidden after differing before and after reseating. Hiding and recovery were verified on the owner's kettle. | FR-LIB-004 |
| OP-10 | Archived HA Core logs covering about 2 h 39 min: matching API and serial in 32 request/reply pairs (`39`: 8; `3A`: 4; `41`: 9; `42`: 2; `4A`: 9, including a `00` rejection). No mismatch in this sample from one kettle. Correlation is unchanged; in particular, API 36 can be unsolicited. | FR-LIB-009 |
| OP-11 | The owner's discovery captures show zero-based field 3 `0.4.9` and field 4 `&&1`. A later HA read reports MCU `1.2` via API 33, separately from registry firmware `0.4.9`. Field 4 is not the literal API 33 version on this kettle; its meaning remains unknown. | FR-LIB-006, FR-LIB-017 |
| OP-12 | The vendor app's discovery suffix is reported as weekday `W`, while this client sends `-1` and other reference clients send `-2`. Owner-kettle replies have been observed for `-1`; do not change the probe without new evidence. | FR-LIB-003 |
| OP-13 | In 18 distinct archived API 36 frames (one 19-second window), raw content offset 1 (immediately following `C8`) was `00` during heating and ready. This is consistent with, but does not establish, the reported normal-mode meaning. Other mode values remain unverified; no schedule APIs were sent for this check. | FR-LIB-004 |
| OP-15 | Protocol journal 2026-12-21 to 12-25 (library 0.4.1, one kettle): 39 API 36 requests were first answered by a push with another serial. In 38 the request serial arrived later on the same connection, always with the push envelope, usually within 0.1–7 s after three buffered pushes and in three cases after about 32 s. Keeping the reply pending until disconnection caused 37 skipped probes and reconnections. The kettle push serial is its own counter (mostly +3), so a coincidental match is possible. Handshakes: 23 attempts failed at the 10 s limit while 19 succeeded after 8–10 s. A dev-bundle journal (2026-12-25/26) showed a push counter stepping +1 per second reach a pending request serial 18 minutes after the request, so a match is accepted only within 90 s. | FR-LIB-002, FR-LIB-009 |
| OP-14 | Six archived initial API A4 frames began with `41`, `4B`, `80`, `9F`, `D3` and `F7`. The first byte is not a fixed `C8`. The remaining layout is unverified, so A4 remains an identity frame, not a status source. | FR-LIB-006 |
