# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Show, check and bump the aioappkettle version.

The library has a Semantic Version ``MAJOR.MINOR.PATCH`` in
``src/aioappkettle/__init__.py``. A bump turns the *Unreleased* changelog
section into a dated version section. Nothing is committed or tagged.
``release-tag`` checks that a tag may be published; it reads the existing
tags (``git tag --list``) from standard input.
"""

from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
LIBRARY_FILE = Path("src/aioappkettle/__init__.py")
CHANGELOG = Path("CHANGELOG.md")
PARTS = ("major", "minor", "patch")
UNRELEASED = "## [Unreleased]"

_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_LIBRARY_RE = re.compile(r'^__version__ = "([^"]*)"$', re.MULTILINE)
_HEADING_RE = re.compile(r"^## \[(?P<version>[^\]]+)\](?: - (?P<date>\S+))?\s*$", re.MULTILINE)


class VersionError(Exception):
    """Inconsistent or invalid version data."""


def parse(version: str) -> tuple[int, int, int]:
    """Return the numeric parts of a ``MAJOR.MINOR.PATCH`` version."""
    match = _VERSION_RE.match(version)
    if match is None:
        raise VersionError(f"{version!r} is not MAJOR.MINOR.PATCH")
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def bumped(version: str, part: str) -> str:
    """Return ``version`` with ``part`` incremented and lower parts reset."""
    major, minor, patch = parse(version)
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    if part == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise VersionError(f"unknown part {part!r}")


def _single(pattern: re.Pattern[str], text: str, what: str) -> re.Match[str]:
    matches = list(pattern.finditer(text))
    if len(matches) != 1:
        raise VersionError(f"expected exactly one {what}, found {len(matches)}")
    return matches[0]


def read_version(root: Path = ROOT) -> str:
    """Read the library version."""
    return _single(_LIBRARY_RE, (root / LIBRARY_FILE).read_text(), "__version__").group(1)


def release_changelog(text: str, version: str, date: dt.date) -> str:
    """Move the *Unreleased* entries into a new dated ``version`` section."""
    match = _single(re.compile(r"^## \[Unreleased\]\s*$", re.MULTILINE), text, UNRELEASED)
    following = _HEADING_RE.search(text, match.end())
    end = following.start() if following else len(text)
    body = text[match.end() : end].strip("\n")
    if not body.strip():
        raise VersionError("the Unreleased section is empty; nothing to release")
    released = f"{UNRELEASED}\n\n## [{version}] - {date.isoformat()}\n\n{body}\n"
    rest = text[end:]
    return text[: match.start()] + released + ("\n" + rest if rest else "")


def check_changelog(text: str, current: str, name: str) -> list[str]:
    """Return problems in the changelog for the ``current`` version."""
    problems: list[str] = []
    headings = list(_HEADING_RE.finditer(text))
    if not headings or headings[0].group("version") != "Unreleased":
        problems.append(f"{name}: the first section must be {UNRELEASED}")
    released = [h for h in headings if h.group("version") != "Unreleased"]
    previous: tuple[int, int, int] | None = None
    for heading in released:
        version, date = heading.group("version"), heading.group("date")
        try:
            numbers = parse(version)
            dt.date.fromisoformat(date or "")
        except ValueError, VersionError:
            problems.append(f"{name}: invalid heading {heading.group(0).strip()!r}")
            continue
        if previous is not None and numbers >= previous:
            problems.append(f"{name}: {version} is not below the section above it")
        previous = numbers
    if released and released[0].group("version") != current:
        problems.append(
            f"{name}: newest section {released[0].group('version')} differs from version {current}"
        )
    return problems


def check(root: Path = ROOT) -> list[str]:
    """Return every versioning problem in the repository."""
    try:
        version = read_version(root)
    except VersionError as err:
        return [str(err)]
    problems: list[str] = []
    try:
        parse(version)
    except VersionError as err:
        problems.append(f"library version: {err}")
    if not (root / CHANGELOG).is_file():
        problems.append(f"{CHANGELOG}: missing")
    else:
        problems += check_changelog((root / CHANGELOG).read_text(), version, str(CHANGELOG))
    return problems


def bump(part: str, root: Path = ROOT, date: dt.date | None = None) -> str:
    """Bump the version by ``part`` and release the changelog; return the new version."""
    if part not in PARTS:
        raise VersionError(f"unknown part {part!r}")
    if problems := check(root):
        raise VersionError("fix before bumping:\n  " + "\n  ".join(problems))
    new = bumped(read_version(root), part)
    today = date or dt.datetime.now().astimezone().date()
    changelog = release_changelog((root / CHANGELOG).read_text(), new, today)
    library = _LIBRARY_RE.sub(f'__version__ = "{new}"', (root / LIBRARY_FILE).read_text())
    (root / CHANGELOG).write_text(changelog)
    (root / LIBRARY_FILE).write_text(library)
    return new


def check_release_tag(tag: str, tags: list[str], version: str) -> list[str]:
    """Return reasons why ``tag`` is not the publishable latest release tag."""
    if tag != f"v{version}":
        return [f"tag {tag!r} does not match version v{version}"]
    if tag not in tags:
        return [f"tag {tag!r} does not exist"]
    releases: list[tuple[int, int, int]] = []
    for name in tags:
        try:
            releases.append(parse(name.removeprefix("v")))
        except VersionError:
            if name.startswith("v"):
                return [f"tag {name!r} is not vMAJOR.MINOR.PATCH"]
    latest = max(releases)
    if parse(version) != latest:
        return [f"tag {tag!r} is not the latest release tag v{'.'.join(map(str, latest))}"]
    return []


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("show", help="print the version")
    sub.add_parser("check", help="fail on an invalid version or changelog")
    bump_parser = sub.add_parser("bump", help="increment the version")
    bump_parser.add_argument("part", choices=PARTS)
    tag_parser = sub.add_parser("release-tag", help="fail unless TAG is the latest release tag")
    tag_parser.add_argument("tag")
    args = parser.parse_args(argv)

    try:
        if args.command == "show":
            sys.stdout.write(f"aioappkettle {read_version()}\n")
        elif args.command == "check":
            if problems := check():
                sys.stderr.write("Versioning problems:\n  " + "\n  ".join(problems) + "\n")
                return 1
            sys.stdout.write("Version consistent.\n")
        elif args.command == "release-tag":
            if problems := check_release_tag(args.tag, sys.stdin.read().split(), read_version()):
                sys.stderr.write("Not publishable:\n  " + "\n  ".join(problems) + "\n")
                return 1
            sys.stdout.write(f"{args.tag} is the latest release tag.\n")
        else:
            new = bump(args.part)
            sys.stdout.write(f"aioappkettle {new}; nothing committed or tagged.\n")
    except VersionError as err:
        sys.stderr.write(f"error: {err}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
