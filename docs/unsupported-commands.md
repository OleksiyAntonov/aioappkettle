<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Unsupported kettle commands

The public Across request encoder has a closed allowlist: it creates packets
only for APIs `33`, `36`, `39`, `3A`, `41`, `42`, `45` and `4A`. Every other
numeric API code, including unknown codes, raises
`AppKettleNotSupportedError` before packet output. UDP smart-config is not an
Across API and has no sender in this library.

The categories below describe the library's policy, not confirmation that
every command behaves as reported on every kettle. Some one-off owner-run
diagnostic attempts are documented in the [design record](design.md); they
are not supported client operations and do not authorize repeating them.
No live command was sent as part of this change.

## Deprecated

| API | Reference description | Policy |
| --- | --- | --- |
| `3B` | Old start keep-warm | Deprecated; superseded by `4A`; not part of the client profile. A prior owner diagnostic received no reply. |
| `3C` | Old stop keep-warm | Deprecated; the supported stop behavior is `3A`; not part of the client profile. A prior owner diagnostic received no reply. |

FR-LIB-020 classifies both commands as deprecated. Their no-response results
in the owner's earlier tests are recorded in [design](design.md), not a
reason to retry or restore them.

## Out of scope

| API / transport | Reference description | Reason and policy |
| --- | --- | --- |
| `31` | Periodic heartbeat | Not sent by supported operations. A prior one-shot diagnostic received an exact echo; a separate 180-second comparison observed seven exact echoes to seven manual heartbeats. Neither establishes benefit or a required interval ([library](design.md), [system](https://oleksiyantonov.github.io/ha-appkettle/design.html)). |
| `3D` | Wi-Fi scan | Wi-Fi configuration and network changes are out of scope; never sent. The reference reports it as confirmed, but this library does not use it. |
| `3E` | Join Wi-Fi by BSSID | Wi-Fi provisioning / adding the kettle to a network is out of scope; never sent. It is also listed under “Also avoid”. |
| `43`, `44` | Read / write schedule | Schedule controls are not implemented because synchronization between the kettle's clock and the client cannot be confirmed. A prior one-shot read-only diagnostic received `C8`; `44` was not sent. |
| `48`, `49` | Wi-Fi / MCU update status | Firmware-update-related queries are outside the supported profile. Prior owner diagnostics received `00` (refused), not a successful status result. |
| UDP `15100` | Wi-Fi smart-config | SSID/password provisioning and adding a kettle to a network are out of scope; this library sends no smart-config packets. |

Setting up an integration entry for a kettle that is already connected to the
user's network remains supported. The exclusion concerns changing the kettle's
Wi-Fi network, not adding the existing device to a client.

## NEVER SEND

These are explicit prohibitions, not candidates for future implementation:

| API | Operation reported by the reference | Risk reported by the reference | Requirement |
| --- | --- | --- | --- |
| `47` | Start MCU firmware update | The update service is no longer available; starting an update could leave the kettle unusable. | FR-LIB-014 |
| `35` | Write unique code / serial number | A factory operation could change the identity relied on by clients. | FR-LIB-015 |

Source: [AppKettle Revival — section 11](https://github.com/narthexfire/appkettle-revival/blob/main/docs/protocol.md#11-untested-and-forbidden-commands-from-the-vendor-app).
These are third-party findings, not independently verified device behavior or
a current check of update-service availability. No live tests are permitted.

The public encoder rejects both codes for every payload and hexadecimal
spelling; there is no override, and no kettle state makes either command
permissible. Automated tests exercise local encoding only. This protects
library-generated Across requests, not packets manually constructed by a
consumer or another program.

## Also avoid

The same reference advises avoiding these commands:

| API | Reference description | Library policy |
| --- | --- | --- |
| `46` | Set Wi-Fi mode; meaning unknown | Not implemented; the encoder rejects it. |
| `3F`, `52`, `53` | Purpose unknown | Not implemented; the encoder rejects them. |
| `3E` | Join Wi-Fi by BSSID, except for a reference-described last-resort procedure | Not implemented; no re-pairing exception. |

FR-LIB-016 requires the encoder to reject these codes without an override.
The [external re-pairing procedure](https://github.com/narthexfire/appkettle-revival/blob/main/docs/re-pairing.md#method-c-last-resort-0x3e-over-an-existing-connection)
does not authorize this library to implement or send `3E`.

The reference states that no factory-reset command exists. This project does
not independently establish that for every firmware revision and provides no
factory-reset operation.

## Boil and schedule fields

The supported boil request (`39`) always encodes `boilType`, `brew` and
`delay` as zero. They are not exposed as controls and are not an alternate
schedule or delayed-boil feature. APIs `43`/`44` remain out of scope until
kettle/client time synchronization can be established and separately reviewed.

## Enforcement and verification

FR-LIB-012, FR-LIB-020 and safety allocations SR-002/SR-007 define the
supported profile and exclusions. Tests use synthetic requests and never
contact a real kettle. Live tests of unsupported operations are not permitted.
