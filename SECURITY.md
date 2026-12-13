<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Security policy

## Supported versions

Only the latest release receives fixes, including security fixes, for as
long as the project is maintained. There is no fixed end date.

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub's
[security advisories](https://github.com/OleksiyAntonov/aioappkettle/security/advisories/new),
not as a public issue. Include the affected version, a description and steps
to reproduce. Do not include your kettle's IMEI or network addresses.

This is a volunteer project with a single maintainer; no response or fix
times are promised. Reports are handled as time allows and fixes are
published in a new release with a CHANGELOG entry.

## Scope notes

The AppKettle local protocol has no authentication or encryption. Anyone on
the same network can control the kettle; isolate it from other clients and
block its internet access. See [Network isolation](README.md#network-isolation).
This library cannot configure or verify firewall rules, control the kettle's
own traffic, or add security to the device itself.
It only sends the read and control requests listed in the
[protocol profile](docs/protocol.md) and never Wi-Fi, configuration or firmware
requests.
