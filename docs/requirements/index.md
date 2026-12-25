<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# aioappkettle — Requirements specification

| Item | Value |
| --- | --- |
| Document | Requirements specification overview |
| Product | `aioappkettle` library |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| Related | [Design](../design.md) |

## Purpose

This repository specifies the software requirements of the `aioappkettle`
library. Each requirement has a stable ID and is traced to design elements
and verification in the Traceability section of its own document. The
[traceability matrix](traceability.md) is generated from these sections.

## Documents

| Document | Content | ID prefixes |
| --- | --- | --- |
| [Functional](functional.md) | Behaviour of the library. | `FR-LIB` |
| [Non-functional](non-functional.md) | Timing limits of the library. | `NFR-PERF` |
| [Safety constraints](safety-constraints.md) | System safety requirements the library implements, with their library mechanisms. | — |
| [Constraints and assumptions](constraints.md) | Device and environment facts the requirements rely on. | — |
| [Writing requirements](writing.md) | Quality checklist and EARS sentence templates for new and changed requirements. | — |
| [Traceability matrix](traceability.md) | Generated requirement → source → design → verification matrix. | — |

```{toctree}
:hidden:

functional
non-functional
safety-constraints
constraints
writing
traceability
```

## Ownership

The library is a component of the AppKettle system. The system level is
owned by the system repository
[`ha-appkettle`](https://github.com/OleksiyAntonov/ha-appkettle):
stakeholder needs (`STK`), safety requirements (`SR`) and the remaining
quality, security and legal requirements. Those documents live there and are not
copied here.

- Every requirement in this repository belongs to the library; source
  tables and the generated Markdown matrix omit the redundant Owner column.
  The packaged JSON manifest retains `owner: Library` for consumers.
- The `Source` column cites system stakeholder needs (`STK-*`). They are
  validated against `ha-appkettle.json`, a committed snapshot of the system
  repository's requirements manifest at a pinned `ref` in `pyproject.toml`.
  To take over changed needs, update `ref` and run `uv run belaypin pull`
  and `make traceability`.
- System safety requirements constrain the library; the
  [safety constraints](safety-constraints.md) map them to library mechanisms
  without creating new IDs.
- `make traceability` (`belaypin trace`) also writes
  `src/aioappkettle/requirements.json`.
  The manifest ships in the package; the system repository reads it to show
  library requirements and their stakeholder coverage in its own matrix.

| Responsibility | Library allocation | System or integration allocation |
| --- | --- | --- |
| Frames, discovery, status and identity | FR-LIB-001..004, FR-LIB-006, FR-LIB-010..011, FR-LIB-017; [protocol profile](../protocol.md) | HA setup, display and identity errors |
| Commands, validation and allowed APIs | FR-LIB-005, FR-LIB-012, FR-LIB-014..016, FR-LIB-020; [safety constraints](safety-constraints.md) | User actions, HA availability, confirmations and errors |
| Sessions and timeouts | FR-LIB-002, FR-LIB-007, FR-LIB-009, NFR-PERF-002 | HA lifecycle and reconnect scheduling |
| Calibration | FR-LIB-008 conversion and serialization | HA wizard, measurements and stored options |
| Network security | FR-LIB-013 and library security guidance | System isolation policy, HA acknowledgement and deployment guidance |

IDs are never renumbered or reused, including when a requirement moves
between repositories.

## Requirement attributes

| Attribute | Values |
| --- | --- |
| Priority | Critical, High, Medium, Low |
| Verification | T = test, I = inspection, A = analysis, D = demonstration |
| Status | Draft, Implemented, Verified, Open (blocked by an open point), Rejected, Obsolete |

Priorities express importance, independently of the normative **shall** wording:
Critical applies to the explicit prohibited-command requirements FR-LIB-014..016
and the fail-closed API profile FR-LIB-020;
High replaces Must, Medium replaces Should, and Low replaces Could.
Rationale columns use a 100px minimum width and otherwise auto-size.

A requirement is **Verified** when its listed tests pass and every part
that can be exercised safely on the owner's kettle has been confirmed there.
Parts that cannot be triggered safely or on purpose (for example a negative
acknowledgement, a foreign IMEI or serial number wrap-around) are verified
by tests only and named as such. The evidence is recorded in the
[live verification record](../live-verification.md). Until
then the status stays `Implemented`, with the missing live checks in
brackets. Every requirement is Verified before a public release.

## Definitions

| Term | Meaning |
| --- | --- |
| Across | Inner binary protocol layer carried in the `data2` JSON field. |
| Wire frame | Outer frame `##00<len>{json}&&` on TCP port 6002. |
| IMEI | Device identifier reported by the kettle. |
| Non-idempotent command | Command whose repetition changes the outcome (for example boil). |
