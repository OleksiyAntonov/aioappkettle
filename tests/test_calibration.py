# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for the water-level calibration (FR-LIB-008)."""

from __future__ import annotations

from typing import Any

import pytest

from aioappkettle import CalibrationPoint, VolumeCalibration

CALIBRATION = VolumeCalibration(
    [
        CalibrationPoint(raw=100, volume_ml=0),
        CalibrationPoint(raw=200, volume_ml=250),
        CalibrationPoint(raw=400, volume_ml=750),
    ]
)


@pytest.mark.parametrize(
    ("raw", "volume"),
    [
        (50, 0),  # below empty is clamped
        (100, 0),
        (140, 100),
        (200, 250),
        (300, 500),
        (400, 750),
        (440, 850),  # extrapolated along the last segment
    ],
)
def test_volume_interpolation(raw: int, volume: int) -> None:
    assert CALIBRATION.volume_ml(raw) == volume


@pytest.mark.parametrize(
    "points",
    [
        [[100, 0]],
        [[100, 0], [100, 250]],
        [[100, 0], [90, 250]],
        [[100, 250], [200, 250]],
    ],
)
def test_rejects_unusable_points(points: list[list[int]]) -> None:
    with pytest.raises(ValueError, match="point"):
        VolumeCalibration.from_list(points)


@pytest.mark.parametrize("data", [None, {"a": 1}, [[1, 2, 3]], [[1, "2"], [3, 4]], [[True, 0]]])
def test_rejects_malformed_storage(data: Any) -> None:
    with pytest.raises(ValueError, match="Calibration"):
        VolumeCalibration.from_list(data)


def test_storage_round_trip() -> None:
    restored = VolumeCalibration.from_list(CALIBRATION.as_list())
    assert restored.points == CALIBRATION.points
