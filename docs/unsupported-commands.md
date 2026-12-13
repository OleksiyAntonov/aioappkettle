<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Unsupported kettle commands

The library deliberately does not implement or send the kettle's Wi-Fi configuration
APIs. The protocol reference identifies API `3D` and API `3E` as Wi-Fi-related,
but their exact operations and payload formats have not been verified against
product-specific documentation or the owner's kettle.

| API | Current status | Reason |
| --- | --- | --- |
| `3D` | Not implemented; never sent | Wi-Fi/configuration API. Exact operation and payload are unverified. |
| `3E` | Not implemented; never sent | Wi-Fi/configuration API. Exact operation and payload are unverified. |

They have no client method. The system
safety requirements prohibit sending Wi-Fi provisioning, credentials, other
configuration, or firmware APIs
(SR-002 and SR-007, see [safety constraints](requirements/safety-constraints.md)).
A malformed or misunderstood configuration command could disrupt
connectivity or make recovery difficult. Wi-Fi setup is outside the
library's scope.

The sole approved setting exception is the literal name operation API `45`
(FR-LIB-019). Its observed payload and read-back do not authorize Wi-Fi
provisioning, firmware updates or any other configuration command.

## NEVER SEND

These are explicit prohibitions, not candidates for future implementation:

| API | Operation reported by the reference | Risk reported by the reference | Requirement |
| --- | --- | --- | --- |
| `47` | Start MCU firmware update | The update service is no longer available; starting an update could leave the kettle unusable. | FR-LIB-014 |
| `35` | Write unique code / serial number | A factory operation could change the identity relied on by clients. | FR-LIB-015 |

Source: [AppKettle Revival — NEVER SEND](https://github.com/narthexfire/appkettle-revival/blob/main/docs/protocol.md#never-send).
These are third-party findings, not independently verified device behavior
or a current check of the update service.

Neither API has a client operation. The public `build_across` encoder
rejects both numeric codes with `AppKettleNotSupportedError`, including
alternative hexadecimal spellings and any payload, before producing a packet.
There is no override, and no kettle state makes either command permissible.
Tests exercise only local encoding; never send these commands to a real
kettle to validate the prohibition.

This protects library-generated Across requests, not arbitrary packets
manually constructed by a consumer or another program. Low-level JSON
framing and reply parsing do not enforce request policy.

## Also avoid

The same [protocol reference](https://github.com/narthexfire/appkettle-revival/blob/main/docs/protocol.md#never-send)
advises avoiding these commands:

| API | Reference description | Library policy |
| --- | --- | --- |
| `46` | Set Wi-Fi mode; meaning unknown | Not implemented; encoder rejects it. |
| `3F` | Purpose unknown | Not implemented; encoder rejects it. |
| `52`, `53` | Purpose unknown | Not implemented; encoder rejects them. |
| `3E` | Avoid except for the reference's last-resort re-pairing procedure | Not implemented; encoder rejects it without a re-pairing exception. |

FR-LIB-016 requires `build_across` to raise `AppKettleNotSupportedError`
for these numeric codes before producing a packet, with any payload and
alternative hexadecimal spellings. No override is provided. The
[external 3E procedure](https://github.com/narthexfire/appkettle-revival/blob/main/docs/re-pairing.md#method-c-last-resort-0x3e-over-an-existing-connection)
does not authorize this library to implement or send it. Wi-Fi pairing
remains an external setup task; that procedure has not been validated here.

The reference states that no factory-reset command exists. This project
does not independently establish that for every firmware revision and
provides no factory-reset operation. Neither unsupported commands nor
firmware updates may be treated as a reset or recovery mechanism.

## What must happen before implementation

Before either Wi-Fi API (`3D` or `3E`) can be implemented, its exact purpose,
request fields,
response and failure behavior must be established from a reliable
product-specific source. Any proposal to change kettle configuration also
needs an explicit safety review, a recovery procedure, updated requirements
and tests. The current prohibition in SR-002 and SR-007 must be reviewed and
formally changed before implementation; this page and the deferred task do
not authorize sending either command.

All automated tests must continue to use a loopback test server and must
never contact a real kettle. Live device tests require the owner's explicit
approval and must not be initiated autonomously.

The boil request (API `39`) also contains brew-time and delay-time bytes that
are currently fixed at zero. They are not separate commands, and their
meanings and supported ranges have not been established. Do not change those
values or treat them as implemented features without product-specific
evidence and a separate safety review.
