<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Versioning

This page defines how the `aioappkettle` library is versioned and released.
Consumers should pin an exact library release (`aioappkettle==X.Y.Z`).

## Version location

The single version source is `__version__` in
`src/aioappkettle/__init__.py`. The package build (`pyproject.toml`), the
documentation and the packaged `requirements.json` read it from there. The
changelog is `CHANGELOG.md`.

Versions use [Semantic Versioning](https://semver.org/) in the form
`MAJOR.MINOR.PATCH` without pre-release or development suffixes, starting at
`0.1.0`.

## Which part to bump

| Part | Meaning |
| --- | --- |
| MAJOR | Incompatible public API change |
| MINOR | New backwards-compatible API or protocol support |
| PATCH | Bug fix without API change |

While the version is below `1.0.0`, breaking changes bump MINOR instead of
MAJOR. A changed requirement in `requirements.json` is part of the release
that ships it.

## Changelog flow

The initial implementation leaves *Unreleased* empty. After that baseline,
add user-visible changes to the *Unreleased* section of `CHANGELOG.md`. A
bump turns those entries into a section
`## [X.Y.Z] - YYYY-MM-DD` (local date) and leaves an empty *Unreleased*
section above it. Released sections are listed newest first.

## Make targets

| Target | Effect |
| --- | --- |
| `make version-show` | Print the version |
| `make version-check` | Fail on an invalid version or a changelog whose newest released section differs from the current version |
| `make version-major`, `-minor`, `-patch` | Bump the version and release the changelog |
| `make version-bump PART=major\|minor\|patch` | Parameterised form of the targets above |

`make version-check` is part of `make check` and CI. A bump refuses to run
when the repository is inconsistent or the *Unreleased* section is empty. It
only edits files: run `make traceability` and `make check`, review the diff,
then commit and tag yourself; the targets never commit, tag or push.

## Releases

A tag `vX.Y.Z` on `main` starts `.github/workflows/release.yml`. It fails
unless the tag equals `__version__`, runs the tests, builds the sdist and
wheel, publishes them to PyPI through trusted publishing (environment
`pypi`) and creates a GitHub release. Consumers update their pin
separately.
