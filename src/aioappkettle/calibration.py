# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Conversion of the raw water level into millilitres (FR-LIB-008)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

_MIN_POINTS = 2


@dataclass(frozen=True, slots=True)
class CalibrationPoint:
    """One measured pair of raw water level and known volume."""

    raw: int
    volume_ml: int


class VolumeCalibration:
    """Piecewise linear mapping from raw water level to millilitres.

    Points must strictly increase in both raw level and volume. Readings below
    the first point are clamped to its volume; readings above the last point
    are extrapolated along the last segment, because the official maximum may
    be exceeded slightly.
    """

    __slots__ = ("_points",)

    def __init__(self, points: Iterable[CalibrationPoint]) -> None:
        """Validate and store the points; raise :class:`ValueError` if unusable."""
        self._points = tuple(points)
        if len(self._points) < _MIN_POINTS:
            raise ValueError("A calibration needs at least two points")
        for lower, upper in zip(self._points, self._points[1:], strict=False):
            if upper.raw <= lower.raw or upper.volume_ml <= lower.volume_ml:
                raise ValueError("Calibration points must strictly increase")

    @property
    def points(self) -> tuple[CalibrationPoint, ...]:
        """Return the calibration points in ascending order."""
        return self._points

    def volume_ml(self, raw: int) -> int:
        """Return the volume for a raw level, rounded to whole millilitres."""
        first = self._points[0]
        if raw <= first.raw:
            return first.volume_ml
        # The first segment ending at or above ``raw``; the last one extrapolates.
        lower, upper = next(
            (
                (low, high)
                for low, high in zip(self._points, self._points[1:], strict=False)
                if raw <= high.raw
            ),
            (self._points[-2], self._points[-1]),
        )
        slope = (upper.volume_ml - lower.volume_ml) / (upper.raw - lower.raw)
        return round(lower.volume_ml + (raw - lower.raw) * slope)

    def as_list(self) -> list[list[int]]:
        """Return ``[[raw, volume_ml], ...]`` for storage."""
        return [[point.raw, point.volume_ml] for point in self._points]

    @classmethod
    def from_list(cls, data: Any) -> VolumeCalibration:
        """Build from :meth:`as_list` output; raise :class:`ValueError` if invalid."""
        if not isinstance(data, list):
            # One error type for every malformed stored value keeps callers simple.
            raise ValueError("Calibration data is not a list")  # noqa: TRY004
        points = []
        for item in data:
            if (
                not isinstance(item, list | tuple)
                or len(item) != 2  # noqa: PLR2004
                or not all(isinstance(value, int) and not isinstance(value, bool) for value in item)
            ):
                raise ValueError("Calibration point is not a pair of integers")
            points.append(CalibrationPoint(raw=item[0], volume_ml=item[1]))
        return cls(points)
