# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for the version tool."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
import shutil

import pytest

from scripts import versioning

DATE = dt.date(2026, 12, 12)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Copy the version file and seed a test-only changelog."""
    library = tmp_path / versioning.LIBRARY_FILE
    library.parent.mkdir(parents=True)
    shutil.copy(versioning.ROOT / versioning.LIBRARY_FILE, library)
    (tmp_path / versioning.CHANGELOG).write_text("## [Unreleased]\n\n- Example change.\n")
    return tmp_path


def test_repository_is_consistent() -> None:
    assert versioning.main(["check"]) == 0


@pytest.mark.parametrize(
    ("part", "expected"), [("major", "2.0.0"), ("minor", "1.3.0"), ("patch", "1.2.4")]
)
def test_bumped_resets_lower_parts(part: str, expected: str) -> None:
    assert versioning.bumped("1.2.3", part) == expected


@pytest.mark.parametrize("version", ["0.1.0.dev0", "1.2", "v1.2.3", "01.2.3a"])
def test_parse_rejects_non_semver(version: str) -> None:
    with pytest.raises(versioning.VersionError):
        versioning.parse(version)


def test_bump_updates_version_and_changelog(repo: Path) -> None:
    current = versioning.read_version(repo)
    expected = versioning.bumped(current, "minor")

    assert versioning.bump("minor", repo, DATE) == expected

    assert f'__version__ = "{expected}"' in (repo / versioning.LIBRARY_FILE).read_text()
    log = (repo / versioning.CHANGELOG).read_text()
    assert f"## [Unreleased]\n\n## [{expected}] - 2026-12-12\n\n" in log
    assert versioning.check(repo) == []


def test_second_bump_keeps_older_sections(repo: Path) -> None:
    log = repo / versioning.CHANGELOG
    first = versioning.bump("patch", repo, DATE)
    log.write_text(log.read_text().replace("## [Unreleased]\n", "## [Unreleased]\n\n- Fix.\n"))

    second = versioning.bump("minor", repo, DATE)

    text = log.read_text()
    assert text.index(f"## [{second}]") < text.index("- Fix.") < text.index(f"## [{first}]")
    assert versioning.check(repo) == []


def test_bump_refuses_empty_unreleased_and_unknown_part(repo: Path) -> None:
    current = versioning.read_version(repo)
    (repo / versioning.CHANGELOG).write_text("## [Unreleased]\n")

    assert versioning.check(repo) == []
    with pytest.raises(versioning.VersionError, match="empty"):
        versioning.bump("patch", repo, DATE)
    with pytest.raises(versioning.VersionError, match="unknown part"):
        versioning.bump("build", repo, DATE)
    assert versioning.read_version(repo) == current


def test_check_reports_problems(repo: Path) -> None:
    library = repo / versioning.LIBRARY_FILE
    current = versioning.read_version(repo)
    library.write_text(library.read_text().replace(f'"{current}"', '"0.1.0.dev0"'))
    log = repo / versioning.CHANGELOG
    log.write_text(log.read_text().replace("## [Unreleased]\n", "## [Unreleased]\n\n## [0.0.9]\n"))

    problems = versioning.check(repo)

    assert any("library version" in p for p in problems)
    assert any("invalid heading" in p for p in problems)
    with pytest.raises(versioning.VersionError, match="fix before bumping"):
        versioning.bump("patch", repo, DATE)
    log.unlink()
    assert any("missing" in p for p in versioning.check(repo))
    library.write_text("")
    assert versioning.check(repo) == ["expected exactly one __version__, found 0"]


def test_check_changelog_order_and_current() -> None:
    text = "## [Unreleased]\n\n## [0.1.0] - 2026-01-01\n\n## [0.2.0] - 2026-01-02\n"
    problems = versioning.check_changelog(text, "0.3.0", "log")
    assert any("not below" in p for p in problems)
    assert any("differs from version 0.3.0" in p for p in problems)
    assert versioning.check_changelog("## [0.1.0] - 2026-01-01\n", "0.1.0", "log") == [
        "log: the first section must be ## [Unreleased]"
    ]


def test_main_commands(
    monkeypatch: pytest.MonkeyPatch, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(versioning, "ROOT", repo)
    monkeypatch.setattr(versioning.bump, "__defaults__", (repo, None))
    monkeypatch.setattr(versioning.check, "__defaults__", (repo,))
    monkeypatch.setattr(versioning.read_version, "__defaults__", (repo,))

    assert versioning.main(["show"]) == 0
    assert capsys.readouterr().out.startswith("aioappkettle ")
    assert versioning.main(["bump", "patch"]) == 0
    assert "nothing committed or tagged" in capsys.readouterr().out
    assert versioning.main(["bump", "patch"]) == 1
    assert "empty" in capsys.readouterr().err
    (repo / versioning.CHANGELOG).unlink()
    assert versioning.main(["check"]) == 1


@pytest.mark.parametrize(
    ("tag", "tags", "problem"),
    [
        ("v1.2.0", ["v1.2.0", "v1.10.0"], "not the latest"),
        ("v1.1.0", ["v1.1.0"], "does not match"),
        ("v1.2.0", ["v1.1.0"], "does not exist"),
        ("v1.2.0", ["v1.2.0", "v1.3.0-rc1"], "not vMAJOR.MINOR.PATCH"),
    ],
)
def test_release_tag_rejects(tag: str, tags: list[str], problem: str) -> None:
    (message,) = versioning.check_release_tag(tag, tags, "1.2.0")
    assert problem in message


def test_release_tag_accepts_latest_numerically() -> None:
    assert versioning.check_release_tag("v1.10.0", ["v1.9.0", "v1.10.0", "docs"], "1.10.0") == []
