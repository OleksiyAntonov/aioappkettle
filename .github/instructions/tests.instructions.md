---
applyTo: "tests/**"
---
<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Test rules

- Network tests use loopback servers only and opt in with the
  `socket_enabled` fixture (pytest-socket blocks all other sockets);
  never contact real devices (SR-009).
- Name the verified requirement IDs in the test module docstring.
- Use documentation addresses (`192.0.2.0/24`) and fake IMEIs.
- Never commit real discovery or session captures, even masked ones; turn
  verified facts into synthetic fixtures. Discovery tests mock the UDP
  transport.
