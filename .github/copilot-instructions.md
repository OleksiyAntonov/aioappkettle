<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Copilot instructions for aioappkettle

Asynchronous, local-only Python library for the AppKettle Wi-Fi kettle. The
system level (stakeholder needs, safety requirements) is owned by the
separate system repository `ha-appkettle`. Do not mention Home Assistant or
the integration in this repository except as the system repository and in
the README "Used by" line.

## Repository layout

| Path | Content |
| --- | --- |
| `src/aioappkettle/` | Library (all protocol and socket code). Published to PyPI. |
| `src/aioappkettle/requirements.json` | Generated library requirements manifest, shipped in the package. |
| `tests/` | Library tests (loopback servers, mocked UDP). |
| `docs/requirements/` | Library requirements (overview in `index.md`). |
| `docs/design.md` | Protocol, architecture and detailed design. |
| `docs/live-verification.md` | Owner-run live verification record per requirement. |
| `docs/conf.py`, `docs/index.md` | Sphinx documentation site (MyST Markdown). |
| `.github/workflows/` | Callers of the belaypin reusable workflows: CI (including docs), CodeQL and release (PyPI job kept locally); TestPyPI. |

## Commands

Use `uv` with Python 3.14.2+. `make check` must pass before you finish:

- `make setup` — `uv sync --python 3.14`
- `make ci-deps` — CI: `uv sync --locked`, never changing the lock file
- `make lint` / `make format` — ruff
- `make markdownlint` / `make spell` — Markdown lint and cspell (English and
  German); add project terms to the `words` list in `cspell.json`
- `make typecheck` — strict mypy
- `make reuse` — SPDX/REUSE compliance
- `make test` — pytest with coverage (minimum 95 %); pytest-socket blocks
  every socket except loopback tests that opt in with `socket_enabled`
- `make traceability` / `make traceability-check` — regenerate or check the
  traceability matrix and `src/aioappkettle/requirements.json`
- `make build` — sdist and wheel in `dist/`; fails if the wheel lacks
  `aioappkettle/requirements.json`
- `make docs` — Sphinx site with warnings as errors; `make docs-serve`
  previews it
- `make version-show` / `make version-check` — show or check the version
- `make version-major|minor|patch` (or `make version-bump PART=…`) — bump
  the version and release the changelog's Unreleased section
- `make build` — sdist and wheel

## Mandatory rules

1. **No framework dependency.** Pure asyncio with the Python standard
   library only. A new runtime dependency needs an OSI license compatible
   with Apache-2.0, an approved reason and an entry in `docs/design.md`.
2. **Public API.** Consumers use only names exported from `aioappkettle`
   (`__all__`). Changing or removing an exported name is a breaking change
   (see `docs/versioning.md`).
3. **Requirements traceability.** Reference requirement IDs (for example
   `FR-LIB-004`) in docstrings and tests. This repository owns `FR-LIB-*` and
   `NFR-PERF-002`; stakeholder needs (`STK`) and safety
   requirements (`SR`) are owned by the system repository and are only
   cited here (`Source` column, safety-constraint mapping). When behaviour
   changes, update the requirement document (including its Traceability
   section) and `docs/design.md` in the same change, then run
   `make traceability`. `docs/requirements/traceability.md` and
   `src/aioappkettle/requirements.json` are generated: never edit them;
   `make check` fails on drift. New and changed requirements follow
   `docs/requirements/writing.md` (ISO/IEC/IEEE 29148 quality checklist,
   EARS sentence templates); do not reformat unchanged requirements.
4. **Safety (see the safety constraints).**
   - Never send bytes for an unverified protocol layer; raise
     `AppKettleNotSupportedError` instead. Never implement Wi-Fi,
     configuration or firmware APIs.
   - Never encode or transmit API `47` (MCU firmware update) or `35`
     (device identity write). `build_across` must reject both numeric
     codes with `AppKettleNotSupportedError`, without an override;
     verification is local-only, never a live kettle experiment
     (FR-LIB-014, FR-LIB-015).
   - Exclude APIs `46`, `3F`, `52`, `53` and `3E` from request encoding
     and transmission with `AppKettleNotSupportedError`, without an
     override or external re-pairing exception (FR-LIB-016). Do not
     implement or infer a factory-reset operation from these codes.
   - Never retry or replay non-idempotent commands; stop has no state
     precondition.
   - Check the kettle's IMEI in every TCP session before any Across request.
   - Validate command ranges before connecting: boil 40–100 °C and 0–30 min
     keep-warm; standalone keep-warm start 1–30 min.
   - Never send commands to a real kettle without explicit user approval.
     Tests use the loopback test server or mocked transports only.
5. **Licensing.** Every file carries the SPDX header naming
   Oleksiy Antonov and `Apache-2.0` (Markdown: HTML comment; JSON: via
   `REUSE.toml`). Never copy code from unlicensed or GPL projects;
   re-implement protocol facts and note their source in `docs/design.md`.
6. **Privacy.** Never commit real IMEIs, IP addresses or captures; use
   documentation ranges such as `192.0.2.0/24`.
7. **Git.** Never commit, tag or push autonomously. Branch flow is
   `main` ← `dev` ← feature branches. The persistent `dev` branch MUST be
   protected by the active `protect_dev` ruleset (rule `deletion`, target
   `refs/heads/dev`, no bypass actors) so automatic head-branch deletion
   after a `dev` → `main` merge never removes it; feature branches may be
   deleted automatically. Dependabot version-update PRs MUST target `dev`
   by setting `target-branch: dev` for every ecosystem in
   `.github/dependabot.yml`.
8. **Lint rules.** When adding or changing a lint/CI rule, update this file
   in the same change with the resulting permanent requirement.
   Library requirement tables MUST omit the Owner column; ownership is
   implicit from repository scope. The generated Markdown traceability
   matrix MUST also omit Owner. The packaged JSON manifest MUST retain
   `owner: Library` for every requirement for consumer compatibility.
   Traceability validation rejects an Owner column in source tables and
   continues to reject foreign requirement IDs.
9. **Changelog.** Until the first release is published, keep *Unreleased*
   in `CHANGELOG.md` empty and add no entries. Afterwards, add user-visible
   changes under *Unreleased*.
10. **Documentation site.** Write documentation in MyST Markdown, not RST
    (autodoc only inside `eval-rst`). `make docs` must build without
    warnings; fix broken links and anchors instead of suppressing them.
    New pages must be added to a toctree in `docs/index.md`. Keep the root
    README compact with direct links to the project's published installation
    and usage manuals. PR and main builds validate docs but never deploy.
    Only the production Release workflow deploys Pages, from the same
    validated tag as the package and only after PyPI succeeds. The visible
    site title includes that release version (`vX.Y.Z`).
11. **Versioning.** `__version__` in `src/aioappkettle/__init__.py` is the
    single `MAJOR.MINOR.PATCH` version without suffixes. Never edit the
    version or release sections by hand: use the `make version-*` targets,
    which refuse an empty Unreleased section and never commit or tag.
    `make version-check` fails when the version is invalid or the newest
    released changelog section differs from it. A release tag `vX.Y.Z` must
    equal `__version__`; only the user creates tags. Tags do not publish:
    the PyPI and TestPyPI workflows start manually and run only from the
    highest `vX.Y.Z` tag, which must be on `main` and equal `__version__`
    (`belaypin version release-tag`).
    Public release requires fresh traceability outputs and every library
    requirement marked exactly `Verified` against recorded evidence
    (`belaypin trace --require-verified`); routine CI may check
    work in progress without requiring all statuses to be `Verified`.
