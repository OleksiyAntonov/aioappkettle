<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# AppKettle Local Protocol: Implementation Profile

| Item | Value |
| --- | --- |
| Status | Informational, work in progress |
| Scope | `aioappkettle` local protocol implementation |
| Evidence | One owner's kettle, firmware 0.4.9, and cited third-party research |

## Abstract

This document describes the local discovery, framing, status and command
formats implemented by `aioappkettle`. It distinguishes observations on one
physical kettle from third-party reports and implementation choices. It is
intended to help implementers interoperate with the device, not to define the
manufacturer's complete protocol.

## 1. Status and conventions

This is an unofficial, RFC-style project document. It is not an IETF Internet
Standard, an Internet-Draft submitted to the IETF, a published RFC, a DIN
standard, or manufacturer documentation. Implementations and other firmware
versions may differ.

This profile describes what this library sends and accepts; it does not
assert requirements on every possible kettle or client. Lowercase words such
as "must" and "should" have their ordinary meaning. The capitalized
requirement terms in BCP 14 are not used to claim protocol-wide requirements.
All examples are synthetic.

Evidence labels in this document:

- **Observed**: observed on the owner's single kettle, firmware 0.4.9.
- **Reported**: documented by a third party, not confirmed on that kettle.
- **Profile**: a library choice, validation rule or implementation limit.
- **Unknown**: insufficient evidence for a protocol-wide conclusion.

The [design](design.md) records detailed verification and unresolved
questions; [library requirements](requirements/index.md) govern the
implementation.

## 2. Transport and session

The profile uses IPv4, TCP port 6002 for commands and status, and UDP port
15103 for discovery. These are local-network interfaces, not an authenticated
cloud API. The kettle is reported to serve one client at a time; users should
disconnect other controllers before use.

The client sends the literal ASCII frame `##000bKeepConnect&&` after opening
a TCP session. It waits for a decodable Across frame and checks the `imei`
reported by the kettle against the configured identifier before sending an
Across request. This identifier is a device identifier, not evidence that it
is a GSM IMEI and not an authentication credential.

For persistent connections the library uses one reader, serializes requests,
and consumes pushed status updates. After 45 seconds without a valid push,
it makes one read-only API 36 request. The send and response wait share one
timeout. A valid status not identified as a push keeps the session for one
additional 45-second push grace period. Only the observed push envelope
(`wifi_cmd` `62` without `app_cmd`) can reset the silence deadline; serials
and explicit status replies cannot. Even after a push, a possible late
API 36 reply prevents another probe on the same connection until an
API 36 frame carrying the outstanding request serial arrives within
90 seconds. A failed
probe or expired grace period closes the session. The library never
automatically replays a command. The default timeout for an exchange is
10 seconds; opening a persistent session until the first Across frame allows
20 seconds, because the owner's kettle often answered `KeepConnect` only after
8–10 seconds. Both timeouts are configurable. These are
**profile** choices, not established device limits.

UDP discovery, including the rename read-back, does not suppress recovery
on an otherwise idle TCP session. A pending TCP reply prevents the probe;
new TCP exchanges wait for a running probe to finish before sending. That
wait, any connection replacement and the exchange itself share a single
timeout after the client lock is acquired.

Push silence invalidates the remembered base position before probing. Until
a fresh status establishes that position, standby (code 2) reports unknown
position, temperature and water level, and the library refuses to start
boiling. If a push finishes the probe or an explicit API 36 read, or an
explicit read times out, the library discards possible late API 36 replies
without applying their status, including when cancellation of the sender
or reply future precedes caller cleanup. After identity verification, an
unattributed API 36 frame does not complete a request. A quarantined reply
that conflicts with heating preconditions prevents any remaining wake or
heating writes
on that connection. The next explicit API 36 exchange uses a new
connection, including for requests queued during replacement. If the
replacement completes its handshake but loses the session before a queued
command is sent, that command may reconnect for its first send. Successful
replacement is silent; failure or cancellation triggers a disconnect
notification. Stop can still use a live session.

## 3. Outer frame

An Across packet is transported as hexadecimal text inside a JSON object.
The library emits this frame:

```text
##00<length><JSON>&&
```

`<length>` is two hexadecimal digits containing the JSON byte length, from
`00` through `ff`. The JSON is UTF-8 encoded; the generated length is
lowercase hexadecimal. Larger payloads are rejected by this implementation.
The decoder requires a valid length and a JSON object. The initial
`KeepConnect` frame in Section 2 is a special non-JSON frame.
The third-party reference writes the length as four hex digits (`LLLL`).
This implementation instead emits the observed `00` prefix followed by a
two-digit length; encrypted `##8…` frames described by the reference are not
implemented.

Requests contain `app_cmd: "62"`, the configured `imei`, an empty `SubDev`,
and `data2` with the Across packet. Replies use `data3` for Across data. A
synthetic request using serial 1 and API `41` is:

```text
##005a{"app_cmd":"62","imei":"TEST-1234","SubDev":"","data2":"AA000D000000000000000001410000B0"}&&
```

TCP is a byte stream: frames can arrive split across reads or together. This
library extracts frames using their prefix and suffix, then validates the
outer length and JSON. Other possible framing variants are outside this
profile.

## 4. Across packet

The decoded byte layout before stuffing is:

| Field | Bytes | Profile encoding |
| --- | --- | --- |
| Head | 1 | `AA` |
| Length | 2 | Big-endian count from prefix through checksum |
| Prefix | 2 | `0100` for API `45`; `0000` for other supported requests |
| Message ID | 6 | Zero |
| Serial | 1 | Request counter from 1 to 255, wrapping to 1 |
| API | 1 | Command or status code |
| Retain | 2 | Zero |
| Content | Variable | API-specific bytes |
| Checksum | 1 | Inverted low byte of the stuffed-byte sum |

For outgoing packets, each `AA` byte after the initial head is followed by
`55`. First compute the length from the unstuffed message and checksum; stuff
the length and message bytes; then XOR the low byte of their sum with `FF` to
obtain the checksum. Stuff the checksum too if it equals `AA`.

The library un-stuffs received packets and checks their head and minimum
length. **It does not validate the received Across length or checksum**.
The outer frame length is checked separately. Do not treat successful parsing
as proof of packet integrity.

Replies are matched to an outstanding request by API code; API `45` additionally
requires the request serial. Other replies are not matched by serial. The
third-party reference says replies echo the request serial. In 33 archived
HA request/reply pairs across APIs `39`, `3A`, `41`, `42` and `4A` on the
owner's kettle, the serial matched for all observed replies, including one
`4A` rejection. This does not establish a guarantee for all firmware or
make API-only matching proof that a particular request caused a reply.
API `36` remains a separate case because it also carries unsolicited status.
After a timeout on a persistent connection, a late reply for that API is
discarded; a later request for the same API uses a new session if the earlier
reply is still outstanding. A timeout does not prove that the kettle did not
execute a command.

## 5. Commands

All codes and contents below are hexadecimal unless noted otherwise. The
following table describes the library profile, not a complete command list.
For commands other than a status request, the library interprets a reply whose
first content byte is `C8` as accepted; other or empty content is reported as
a rejection. The precise meanings of other reply bytes remain **unknown**.

| API | Operation | Request content | Evidence |
| --- | --- | --- | --- |
| `33` | Read device information | Empty | Observed via a manual diagnostic and the library's decoded read at HA startup |
| `36` | Read status | Empty | Observed |
| `39` | Start heating | `00`, target °C, keep-warm minutes, `00`, `00` | Observed |
| `3A` | Stop | Empty | Observed during heating and active keep-warm |
| `41` | Wake | Empty | Observed |
| `42` | Standby | Empty | Observed |
| `45` | Set literal kettle name | `04`, UTF-8 byte length, name bytes | Owner-run HA rename and exact discovery read-back |
| `4A` | Start keep-warm | One byte: duration in minutes | Acknowledged and observed locally |

### 5.2 Supported request scope

The public request encoder emits only the eight APIs in the table. The
[AppKettle Revival reference section 11](https://github.com/narthexfire/appkettle-revival/blob/main/docs/protocol.md#11-untested-and-forbidden-commands-from-the-vendor-app)
also describes commands which this profile deliberately does not implement:
`3B`/`3C` are deprecated; `31`, `43`/`44`, `48`/`49`, `3D` and `3E` are
out of scope; `35`/`47` must never be sent; and `46`, `3F`, `52` and `53`
are avoided. `3E` is both an avoided command and Wi-Fi network joining, which
is outside scope. `3D` is described as a Wi-Fi scan; the reference labels it
confirmed, but this library does not use it.

The library does not implement Wi-Fi provisioning or adding a kettle,
including smart-config over UDP 15100. It does not read or write schedules
(`43`/`44`): the integration cannot confirm that its clock is synchronized
with the kettle. It also does not send the vendor app's periodic heartbeat
(`31`) or query firmware-update status (`48`/`49`). The encoder rejects these
and all unknown API codes before producing a packet. API `39` always uses
zero for `boilType`, `brew` and `delay`; schedule and delayed-boil fields
cannot be set through the public API.

For `33`, one manual request on the owner's firmware 0.4.9 returned `C8`
followed by data. Another manual attempt timed out. Later, the
library's decoded read at HA startup sent one request and received a reply
with the same serial (`2`); HA diagnostics reported MCU `1.2` and nominal
power `2400 W`, with the Wi-Fi name redacted. The Across length and checksum
were not validated. The [third-party reference](https://github.com/narthexfire/appkettle-revival/blob/main/docs/protocol.md#11-untested-and-forbidden-commands-from-the-vendor-app)
reports identity, Wi-Fi name, firmware versions and power in this reply, but
does not specify their byte layout. In the observed reply, three one-byte
length-prefixed fields follow `C8`: an unidentified field, the Wi-Fi name
and MCU firmware version; the owner confirmed the latter two values. The
observed fifth field is decimal text matching the kettle's discovery `power`
and its owner-confirmed 2400 W nominal rating. The library reports it in watts
as nominal power, not a live power or energy measurement. This interpretation
is based on one kettle; other models need verification. The intervening
fourth field contains a non-printable byte and is not decoded as a Wi-Fi
version. A distinct discovery firmware version is not assumed to be the MCU
version. The library returns the decoded fields on request or the complete
content as raw bytes. It rejects truncated or invalid encoded fields. This
response can contain private information and is redacted from library debug
logs; callers must protect raw responses.

For `39`, the profile accepts a target of 40–100 °C and a keep-warm duration
of 0–30 minutes, where zero requests no keep-warm after heating. It checks
status first, refuses an off-base kettle and sends `41` unless the kettle is
already heating or keeping warm. The final two bytes remain zero; their
meaning is not verified by this project.

For standalone `4A`, the profile accepts 1–30 minutes. Before sending, it
requests status in the same locked session and rejects standby, unknown
temperature, or temperature below 60 °C. It sends no automatic wake and
uses no fallback command. A third-party report describes `4A`
working on one kettle after a boil, with water at least 60 °C, and being
refused in standby. The owner confirmed 60 °C as the boundary; a standby
test at 66 °C returned `00` for 4A `03`. A three-minute 4A was acknowledged
and the countdown observed locally. At 59 °C, another 4A was acknowledged
without an observed transition to keep-warm. In one ready-state
observation at 65 °C, the target changed
from 80 to 65 °C; this does not establish a general target-selection rule.
In particular, the profile does not infer a
successful state change from a sent request or a timeout.
API 36 replies and unsolicited status pushes cannot reliably be distinguished
by their serials; the first matching status can satisfy the request. This
check is not atomic with the device's execution and cannot prevent another
controller or the device itself changing state after the reported status.
Unknown state codes are not otherwise classified or rejected when the
temperature is known; only the evidenced conditions above are enforced.

The old `3B` and `3C` mappings appear in third-party material, but did not
receive replies in the owner's tests and are not sent by this profile.
Ordinary stop `3A` was observed to terminate active keep-warm; stopping while
heating also stops the heating operation.

These are synthetic Across packets produced by the library, excluding the
outer JSON frame:

| Operation | Serial | Content | Packet |
| --- | --- | --- | --- |
| Wake | 1 | Empty | `AA000D000000000000000001410000B0` |
| Heat to 80 °C, keep warm 3 min | 2 | `0050030000` | `AA001200000000000000000239000000500300005F` |
| Stop | 3 | Empty | `AA000D0000000000000000033A0000B5` |
| Start keep-warm 5 min | 4 | `05` | `AA000E0000000000000000044A0000059E` |

Examples show formatting only. They are not authorization to send packets or
evidence that a particular kettle accepts an operation.

### 5.1 Kettle name

`async_set_name` validates 1–32 UTF-8 bytes of non-empty printable text without
leading/trailing whitespace, before opening a connection. The literal name is
sent with prefix `0100`; no `AK_` prefix is added or removed. A matching
API/serial `C8` is followed by one identity-checked discovery probe after a
one-second settling interval. Exact name equality is required for success.
The write and read-back share the client lock; commands are never replayed.

The owner observed full read-back of 32- and 33-byte ASCII names and a 32-byte
UTF-8 name containing 16 umlaut characters. The chosen 32-byte write limit is
application policy, not a measured firmware maximum. A timeout or read-back
failure may follow an applied write; inspect fresh discovery before deciding
on another explicit change. The ordinary library has no 33-byte override.
The command changes the stored setup AP name, not the joined network's SSID
or credentials. Setup AP broadcasting and vendor-app display were not verified
for these boundary examples.

## 6. Status data

The library removes a leading `C8` acknowledgement only when the content is
exactly 11 bytes, then interprets the status block as follows. Multi-byte
numeric fields are big-endian.

| Offset | Bytes | Interpretation |
| --- | --- | --- |
| 0 | 1 | The reference calls this boil mode: 0 normal, 1 favorite, 2/3 schedule, 4 baby bottle. The library leaves it uninterpreted. |
| 1 | 1 | State code |
| 2 | 2 | Keep-warm time remaining, seconds |
| 4 | 1 | Temperature, °C |
| 5 | 1 | Target temperature, °C |
| 6 | 2 | Raw water level |
| 8 | 1 | The reference calls this `brew`, matching API 39 content byte 4; unparsed. |
| 9 | 1 | The reference calls this `delay`, matching API 39 content byte 5; unparsed. |

These are offsets after the optional leading `C8` has been removed. The
mode-position byte was `00` in 18 archived API `36` frames during heating
and ready. This is consistent with the reported normal-mode value but does not
validate the mode mapping, other modes or the trailing-field meanings.
The library does not expose mode or schedule data. Do not send APIs `43`/`44`
to verify these fields. Six archived initial API `A4` frames had six distinct
first bytes, none `C8`, consistent with the reference's variable first
byte. This profile uses the initial frame for identity only; the rest of
the `A4` layout has not been validated for status parsing.

State codes are `0` off base, `1` needs re-seat, `2` standby, `3` ready,
`4` heating and `5` keep-warm. Other codes are exposed as unknown, with the
raw code preserved. Code `2` does not establish base position by itself. The
client retains the last confirmed position through standby; after code `0`,
standby readings stay unknown until a seated state (codes `1`, `3`, `4` or
`5`) is reported. If standby is the first status, position and readings are
unknown. Unknown state codes do not change the last confirmed position, but
their measurements remain unknown. State `1` reflects an observation on the
owner's kettle, not a confirmed manufacturer definition. The library exposes
the reported seconds and also rounds them up to whole minutes, hides
temperature and water level when off base, and hides water level in needs
re-seat.
The kettle can report a nonzero duration in ready after a
keep-warm cycle, so that value is not necessarily active remaining time.

The raw level is not assumed to be millilitres. Optional local calibration
converts it using user-measured points; calibration does not configure the
kettle. Status frames and the 3-minute countdown were observed on the owner's
kettle.

## 7. Discovery

The client sends ASCII `Probe#YYYY-MM-DD-HH-MM-SS-1` to UDP port 15103, using
local time. The reference describes the vendor app's suffix as the weekday
(`W`, Sunday zero) and says other clients send `-2`; this implementation
uses `-1`, which has received replies on the owner's kettle. Broadcast
discovery sends it to the selected broadcast address;
host probing sends the same probe to the resolved IPv4 address. The observed
kettle broadcasts its reply to port 15103 on its own subnet even for a
unicast probe. Across routed networks a probe can therefore be transmitted
without its reply reaching the client.

The parser accepts UTF-8 fields separated by `#`: field 0 is the device
identifier, field 3 is exposed as the firmware string, and fields 6 onward
form a JSON object. The reference describes field 4 as `mcuVersion`; this
profile leaves it opaque. The owner's archived discovery replies contain
`&&1` in field 4, not the literal API `33` MCU version `1.2`; field 3
contains `0.4.9`. No encoding or equivalence for field 4 is established.
Other fields are not interpreted. For `deviceStatus`, a 20-hex-digit
value is required for the currently supported partial decoding: byte 1 is
used as an on-base flag and bytes 6–7 as a raw big-endian level. Other
interpretations are hypotheses; see [design](design.md).

`AP_ssid` is exposed as the literal `KettleInfo.name`, distinct from the
joined network's `devRouter`/`wifi_ssid`. Missing, blank or non-string names
are unknown; other existing strings, including names above the write limit,
remain readable without stripping a prefix or trimming the value.

## 8. Failure, safety and security considerations

The protocol has no authentication or encryption in the implemented local
mode. A reachable client can potentially control a heating appliance; an IMEI
comparison prevents accidental cross-device control but does not authenticate
the device or client. Restrict network access and operate the appliance only
with water and under supervision.

Isolate the kettle from other clients and block its internet access. The
library does not enforce firewall rules or control the kettle's own traffic.
[AppKettle Revival](https://github.com/narthexfire/appkettle-revival/blob/main/docs/protocol.md#12-the-vendor-cloud)
reports an attempt to contact `query.jingxuncloud.com`; this project has not
independently verified that traffic or the service's current state. Do not
rely on blocking a single name or previously observed address. See
[network isolation guidance](https://github.com/OleksiyAntonov/aioappkettle#network-isolation).

Do not automatically retry a timed-out heating command: execution is
uncertain. Inspect subsequent status and physical indicators instead. A
negative acknowledgement is reported rather than silently treated as success.
Other commands outside the eight-code allowlist are rejected by the public
encoder; see [unsupported commands](unsupported-commands.md). This includes
deprecated `3B`/`3C`; out-of-scope heartbeat `31`, Wi-Fi scan `3D`, schedule
`43`/`44`, firmware-update status `48`/`49`, Wi-Fi join `3E`, and smart-config
UDP 15100; prohibited `47` (start MCU firmware update) and `35` (write unique
code / serial number); and avoided `46` (reported as set Wi-Fi mode, meaning
unknown), `3F`, `52`, `53` (purpose unknown), and `3E`. The reference's
last-resort `3E` re-pairing exception is outside this profile. Schedule
commands are excluded because client/kettle clock synchronization is
unconfirmed. Smart-config changes network credentials and is not implemented.
The [reference's NEVER SEND warning](https://github.com/narthexfire/appkettle-revival/blob/main/docs/protocol.md#11-untested-and-forbidden-commands-from-the-vendor-app)
reports risks of an unusable kettle and changed device identity for `47` and
`35`; these consequences and current update-service availability have not
been independently verified. No live tests of excluded commands are permitted.
The reference states that no factory-reset command exists; this project has
not independently established that for all firmware and implements no
factory-reset operation.

Diagnostic logs can contain network addresses and device identifiers. Remove
them before sharing. Examples in this document do not contain real device
identifiers, addresses or captures.

## 9. IANA considerations

This unofficial document makes no IANA requests and does not register ports,
protocol values or names.

## 10. References

- [RFC 7322: RFC Style Guide](https://www.rfc-editor.org/info/rfc7322).
- [RFC 2119](https://www.rfc-editor.org/info/rfc2119) and
  [RFC 8174](https://www.rfc-editor.org/info/rfc8174): BCP 14 terminology.
- [Michael-Hutchinson/appkettle](https://github.com/Michael-Hutchinson/appkettle):
  independent public protocol implementation.
- [AppKettle Revival protocol](https://github.com/narthexfire/appkettle-revival/blob/main/docs/protocol.md):
  third-party report for `4A` and the never-send warnings for `35` and `47`;
  the project also cites the preceding reference.
- [Design](design.md) and [live verification](live-verification.md):
  project observations, detailed evidence and open questions.
