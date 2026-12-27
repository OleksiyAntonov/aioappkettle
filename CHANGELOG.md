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

## [0.4.3] - 2026-12-27

- Build and release with belaypin 0.4.0; `make audit` also checks the
  Makefile targets. The Makefile targets follow the belaypin template order.
  The library itself is unchanged.

## [0.4.2] - 2026-12-27

- Build and release with belaypin 0.3.0; `make audit` checks the GitHub
  repository settings read-only. The library itself is unchanged.

- Clear a possible late API 36 reply when a frame with the outstanding
  request serial arrives within 90 s, so the silence probe is no longer
  skipped for the rest of the session after a push answered the status
  request. Later matches come from the kettle's push counter and are ignored.
- `AppKettleClient(handshake_timeout=20.0)` bounds opening a persistent
  session separately from the 10-second request timeout.
- The protocol journal records `late_status_reply` and
  `late_status_reply_ignored` with their age, the handshake timeout of
  each connection attempt and the size, parser reason and Across header of
  malformed frames.

## [0.4.1] - 2026-12-21

- Strip API 36 acknowledgement bytes before validating status length; ignore
  overlong status frames without changing the last confirmed base position,
  and record their raw status bytes in the opt-in protocol journal.

## [0.4.0] - 2026-12-19

### Added

- `KettleStatus.keep_warm_remaining_s` exposes the keep-warm time remaining
  in the seconds reported by the kettle, so clients can show a `mm:ss`
  countdown; `keep_warm_remaining_min` is unchanged.
- The protocol journal marks each received frame with `push_envelope` and
  records `status_probe_skipped` with the guard that blocked a silence probe
  (`request_waiting`, `unanswered_apis`, `status_reply_pending`).

### Changed

- Target Dependabot version-update pull requests at `dev`.
- Probe once with read-only API 36 after a persistent session stops receiving
  status; keep the session for one push grace period after a successful probe.
- Keep the last confirmed base position for the client's lifetime across
  standalone exchanges, session loss, push silence and reconnects, so standby
  after a reconnect keeps showing temperature and water level. An IMEI probe
  that reports another IMEI leaves the position unchanged.
- Boil refuses only an explicit off-base position; an unknown position is
  woken (API 41) and boiled. If the kettle rejects API 39, boil wakes it once
  more and resends API 39 once; timeouts are never retried.
- Discard possible late status replies after a read times out or a push
  completes a status read or recovery probe. Reconnect before the next
  status-dependent operation, including queued reads. Successful replacement
  is silent; failure or cancellation notifies the disconnect callback.
- Ignore unattributed status frames during reads. Reject pending wake or
  heating commands when a quarantined reply conflicts with their status
  preconditions. Stop remains available.
- Send a queued Stop on a fresh connection if a replacement session dies
  after its handshake but before Stop was sent.
- Use one operation timeout for probe waiting, reconnection and requests
  after acquiring the client lock.
- Quarantine late status replies when a send is cancelled during drain.
  Explicitly cancelling an operation waiting for a probe closes the session.
- Report the timeout used by the running status probe, not the current
  setting if it changed after the probe started.

### Fixed

- A status push that echoes the active API 36 request serial now completes that
  read without leaving a stale late-reply guard. This allows the one bounded
  silence probe after 45 seconds; ambiguous pushed replies remain quarantined.
- Boil on a live persistent session uses the newest pushed status instead of
  sending API 36. A status read answered only by a push no longer forces a
  new connection before boil; a sleeping base could miss that connection's
  deadline, so neither API 41 nor API 39 was sent.
- Standalone keep-warm start on a live persistent session checks the newest
  pushed status instead of sending API 36 before 4A. The status guards are
  unchanged: standby, unknown or sub-60 °C temperatures are still refused
  without sending 4A. This removes the session replacement observed before
  4A when an earlier status read could still be answered late.

## [0.3.0] - 2026-12-16

- Add the `AppKettleClient(..., on_base=...)` option to seed a recently
  confirmed base position, so that standby after a short restart keeps its
  readings; a status that establishes position replaces it.
- Track base position from every status frame exactly once, in receive order,
  including the session's first frame and statuses received while waiting
  for another reply; frames from another kettle are ignored.
- Forget the base position when a session ends (standalone exchange, closed
  or lost persistent session), so a new session starts unknown unless seeded.
- Refuse boil when the newest received status shows the kettle off its base,
  including a status received together with or right after the status reply
  and a removal reported while the wake command is answered; keep-warm checks
  the same newest status. Standalone sessions apply buffered frames first.
- An IMEI probe that received a status forgets the base position when it
  closes.
- Apply buffered status frames before completing standalone exchanges or
  persistent command waiters; accept IMEI-less `wifi_cmd` 62 pushes only
  after the persistent session's initial identity has been verified.
- Drain buffered status frames after standalone negative acknowledgements,
  cancel the persistent reader before disconnect notification, and preserve
  later command replies when an earlier waiter times out during dispatch.
- Preserve a received command rejection when parsing a following buffered
  status fails, while still reporting persistent protocol failures.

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
