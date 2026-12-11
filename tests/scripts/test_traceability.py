# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for the traceability matrix and manifest generator."""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import pytest

from scripts import traceability


@pytest.fixture
def req_dir(tmp_path: Path) -> Path:
    """Copy the real requirement documents and manifest into a temporary folder."""
    target = tmp_path / "requirements"
    shutil.copytree(traceability.REQUIREMENTS_DIR, target)
    shutil.copy(traceability.MANIFEST_FILE, tmp_path / "requirements.json")
    return target


def _args(req_dir: Path, *extra: str) -> list[str]:
    return [*extra, "--dir", str(req_dir), "--manifest", str(req_dir.parent / "requirements.json")]


def test_committed_outputs_are_current() -> None:
    assert traceability.main(["--check"]) == 0


def test_expand_ids_lists_and_ranges() -> None:
    assert traceability.expand_ids("FR-LIB-001, NFR-PERF-001..003") == [
        "FR-LIB-001",
        "NFR-PERF-001",
        "NFR-PERF-002",
        "NFR-PERF-003",
    ]
    with pytest.raises(traceability.TraceabilityError):
        traceability.expand_ids("NFR-PERF-003..001")
    with pytest.raises(traceability.TraceabilityError):
        traceability.expand_ids("FR-INT-001")


@pytest.mark.parametrize("output", ["traceability.md", "../requirements.json"])
def test_check_detects_stale_output(req_dir: Path, output: str) -> None:
    path = req_dir / output
    path.write_text(path.read_text("utf-8") + "edited\n", "utf-8")
    assert traceability.main(_args(req_dir, "--check")) == 1
    assert traceability.main(_args(req_dir)) == 0
    assert traceability.main(_args(req_dir, "--check")) == 0


def test_manifest_content(req_dir: Path) -> None:
    manifest = json.loads(traceability.render_manifest(traceability.collect(req_dir)))
    assert manifest["schema"] == traceability.MANIFEST_SCHEMA
    assert manifest["package"] == "aioappkettle"
    first = manifest["requirements"][0]
    assert first["id"] == "FR-LIB-001"
    assert first["owner"] == "Library"
    assert first["sources"] == ["STK-001"]
    assert first["requirement"].startswith("The library shall encode")
    assert manifest["requirements"][-1]["id"] == "NFR-PERF-002"


def test_untraced_requirement_fails(req_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    functional = req_dir / "functional.md"
    text = functional.read_text("utf-8")
    row = next(line for line in text.splitlines() if line.startswith("| FR-LIB-001 | `"))
    functional.write_text(text.replace(row + "\n", ""), "utf-8")
    assert traceability.main(_args(req_dir, "--check")) == 1
    assert "FR-LIB-001 is not traced" in capsys.readouterr().err


def test_owner_must_be_library(req_dir: Path) -> None:
    functional = req_dir / "functional.md"
    functional.write_text(
        functional.read_text("utf-8").replace(
            "| STK-001 | Library |", "| STK-001 | Integration |", 1
        ),
        "utf-8",
    )
    with pytest.raises(traceability.TraceabilityError, match="FR-LIB-001 must be owned by Library"):
        traceability.collect(req_dir)


def test_missing_owner_column_fails(req_dir: Path) -> None:
    functional = req_dir / "functional.md"
    functional.write_text(
        functional.read_text("utf-8").replace(
            "| Status | Source | Owner |", "| Status | Source |", 1
        ),
        "utf-8",
    )
    with pytest.raises(traceability.TraceabilityError, match="requires an Owner"):
        traceability.collect(req_dir)


def test_foreign_and_duplicate_ids_fail(req_dir: Path) -> None:
    functional = req_dir / "functional.md"
    text = functional.read_text("utf-8")
    row = next(line for line in text.splitlines() if line.startswith("| FR-LIB-001 | The"))
    functional.write_text(text.replace(row, row + "\n" + row), "utf-8")
    with pytest.raises(traceability.TraceabilityError, match="duplicate ID FR-LIB-001"):
        traceability.collect(req_dir)
    functional.write_text(text.replace("| FR-LIB-001 | The", "| FR-INT-001 | The"), "utf-8")
    with pytest.raises(traceability.TraceabilityError, match="invalid ID"):
        traceability.collect(req_dir)
