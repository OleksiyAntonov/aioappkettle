<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Contributing

Participation in this project is governed by the
[Code of Conduct](CODE_OF_CONDUCT.md). Accessibility barriers are bugs; see
[ACCESSIBILITY.md](ACCESSIBILITY.md) for how to report them.

## Setup

Requires [uv](https://docs.astral.sh/uv/), Python 3.14.2 or newer and
[Node.js](https://nodejs.org/) (for markdownlint and cspell via `npx`).

```bash
make setup   # uv sync --python 3.14
make check   # lint, spell check, tests with coverage, traceability, build, docs
make spell   # English and German spell check only
make docs-serve  # documentation preview at http://127.0.0.1:8000
```

Run `make help` for all targets.
Add legitimate project terms to the `words` list in [cspell.json](cspell.json).

## Rules

- **License:** contributions are accepted under Apache-2.0 (inbound =
  outbound). Every new file needs the SPDX header (see existing files);
  JSON files are covered by `REUSE.toml`. `make reuse` must pass.
- **Clean room:** never copy code from projects without a license or with an
  incompatible license (for example GPL). Protocol facts may be
  re-implemented. Name the source of each protocol fact in `docs/design.md`.
- **No framework dependency:** the library uses the Python standard
  library only; a new runtime dependency needs an approved, recorded reason.
- **Traceability:** reference requirement IDs from
  [docs/requirements/](docs/requirements/index.md) in code docstrings and
  tests. Run `make traceability` after changing a requirement; it
  regenerates the [traceability matrix](docs/requirements/traceability.md)
  and the packaged `src/aioappkettle/requirements.json`. Never edit either
  by hand; `make check` and CI fail when they are stale.
- **Safety:** read the [safety constraints](docs/requirements/safety-constraints.md)
  first. Never send commands to a real kettle from automated tests; network
  tests use loopback servers only.
- **Changelog:** keep *Unreleased* in `CHANGELOG.md` empty until the first
  release is published; afterwards add an entry there for each change.
- **Versions:** bump only with the `make version-*` targets; see
  [docs/versioning.md](docs/versioning.md).

## Commit messages

Use short imperative subjects, for example `Add boil command`.
