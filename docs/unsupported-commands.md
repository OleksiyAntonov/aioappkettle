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

They have no client method, so no consumer can send them. The system
safety requirements prohibit sending Wi-Fi, configuration, or firmware APIs
(SR-002 and SR-007, see [safety constraints](requirements/safety-constraints.md)).
A malformed or misunderstood configuration command could disrupt
connectivity or make recovery difficult. Wi-Fi setup is outside the
library's scope.

## What must happen before implementation

Before either API can be implemented, its exact purpose, request fields,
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
