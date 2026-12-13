<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Accessibility

## Commitment

`aioappkettle` aims to be usable by everyone, including people who use
assistive technologies such as screen readers, keyboard-only navigation,
magnification or high-contrast settings. Accessibility barriers in the
documentation are treated as bugs. The project makes no formal conformance
claim (for example to WCAG 2.2) because no accessibility audit has been
performed.

## Supported environments

- **Library:** `aioappkettle` is a Python library without a user interface.
  Its public API, exceptions and log messages are plain English text.
  Applications that use it, such as the
  [Home Assistant integration](https://github.com/OleksiyAntonov/ha-appkettle),
  are responsible for the accessibility of their own interfaces.
- **Documentation:** the
  [documentation site](https://oleksiyantonov.github.io/aioappkettle/) uses
  the Sphinx Furo theme with light and dark modes and works in current
  desktop and mobile browsers. The README is readable directly on GitHub and
  PyPI.

## Known limitations

- Accessibility of the documentation has not been tested with screen readers
  or other assistive technologies.
- Documentation, exceptions and log messages are available in English only.
- Requirement and traceability tables on the documentation site are wide and
  need horizontal scrolling on narrow screens.

## Reporting barriers

Please report any barrier you encounter with the
[accessibility issue form](https://github.com/OleksiyAntonov/aioappkettle/issues/new?template=accessibility.yml).
Describe what you tried to do, what happened, and which assistive technology
or browser you used. Reports are answered on a best-effort basis.
