<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# aioappkettle changelog

All notable changes to the `aioappkettle` library are documented here.
The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the library uses
[Semantic Versioning](https://semver.org/); see the
[versioning strategy](docs/versioning.md).

## [Unreleased]

## [0.2.1] - 2026-12-16

- Add the `AppKettleClient(..., on_base=...)` option to seed a recently
  confirmed base position, so that standby after a short restart keeps its
  readings; a status that establishes position replaces it.

## [0.2.0] - 2026-12-15

- Preserve confirmed off-base position through standby, hiding stale
  temperature and water-level readings until a seated state is reported.
- Add `KettleStatus.on_base` (`True`, `False` or `None` when unknown).
- Reject boil while the kettle is confirmed off the base.

## [0.1.3] - 2026-12-15

- Add installation and usage manuals and link them from the package README.
- Publish version-labelled documentation from the same tag as the PyPI release.

## [0.1.2] - 2026-12-14

- Mark the package as Beta.

## [0.1.1] - 2026-12-14

- Initial public release.
