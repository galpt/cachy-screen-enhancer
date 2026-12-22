"""Colorimetry: matrices, chromaticities, RGB color spaces and adaptation."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import Iterable, NamedTuple, Sequence

Vector = tuple[float, float, float]


class Matrix3:
    """An immutable 3x3 matrix."""

    __slots__ = ("_rows",)

    def __init__(self, rows: Iterable[Sequence[float]]) -> None:
        self._rows = tuple(tuple(float(value) for value in row) for row in rows)
        if len(self._rows) != 3 or any(len(row) != 3 for row in self._rows):
            raise ValueError("a 3x3 matrix needs three rows of three values")

    @classmethod
    def diagonal(cls, values: Vector) -> Matrix3:
        x, y, z = values
        return cls(((x, 0, 0), (0, y, 0), (0, 0, z)))

    @classmethod
    def identity(cls) -> Matrix3:
        return cls.diagonal((1, 1, 1))

    @classmethod
    def from_columns(cls, columns: Iterable[Vector]) -> Matrix3:
        return cls(zip(*columns))

    @property
    def rows(self) -> tuple[tuple[float, ...], ...]:
        return self._rows

    @property
    def columns(self) -> tuple[tuple[float, ...], ...]:
        return tuple(zip(*self._rows))

    @property
    def determinant(self) -> float:
        (a, b, c), (d, e, f), (g, h, i) = self._rows
        return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)

    def __matmul__(self, other: Matrix3) -> Matrix3:
        return Matrix3.from_columns(self.apply(column) for column in other.columns)

    def apply(self, vector: Sequence[float]) -> Vector:
        x, y, z = vector
        return tuple(a * x + b * y + c * z for a, b, c in self._rows)

    def inverse(self) -> Matrix3:
        determinant = self.determinant
        if abs(determinant) < 1e-12:
            raise ValueError("the matrix is singular")
        (a, b, c), (d, e, f), (g, h, i) = self._rows
        adjugate = (
            (e * i - f * h, c * h - b * i, b * f - c * e),
            (f * g - d * i, a * i - c * g, c * d - a * f),
            (d * h - e * g, b * g - a * h, a * e - b * d),
        )
        return Matrix3([value / determinant for value in row] for row in adjugate)

    def distance(self, other: Matrix3) -> float:
        """Return the largest absolute difference between two elements."""
        return max(
            abs(a - b)
            for row, other_row in zip(self._rows, other._rows)
            for a, b in zip(row, other_row)
        )


class Chromaticity(NamedTuple):
    """CIE 1931 xy coordinates."""

    x: float
    y: float

    @classmethod
    def from_xyz(cls, xyz: Vector) -> Chromaticity:
        total = sum(xyz)
        return cls(xyz[0] / total, xyz[1] / total)

    @property
    def xyz(self) -> Vector:
        """Tristimulus values at a luminance of one."""
        return (self.x / self.y, 1.0, (1 - self.x - self.y) / self.y)


D65 = Chromaticity(0.3127, 0.3290)
# The profile connection space white, with the digits the ICC specification gives.
D50_XYZ: Vector = (0.9642, 1.0, 0.8249)

_BRADFORD = Matrix3((
    (0.8951, 0.2664, -0.1614),
    (-0.7502, 1.7135, 0.0367),
    (0.0389, -0.0685, 1.0296),
))


def adaptation(source: Vector, destination: Vector) -> Matrix3:
    """Return the Bradford transform between two white points."""
    cones = zip(_BRADFORD.apply(destination), _BRADFORD.apply(source))
    gains = tuple(after / before for after, before in cones)
    return _BRADFORD.inverse() @ Matrix3.diagonal(gains) @ _BRADFORD


@dataclass(frozen=True)
class ColorSpace:
    """An additive RGB color space, defined by its primaries and white point."""

    name: str
    red: Chromaticity
    green: Chromaticity
    blue: Chromaticity
    white: Chromaticity = D65

    def __post_init__(self) -> None:
        points = (self.red, self.green, self.blue, self.white)
        # The red primary of P3 has no Z at all, so rounding may put it past the edge.
        if any(not (0 < x < 1 and 0 < y < 1 and x + y < 1 + 1e-4) for x, y in points):
            raise ValueError(f"{self.name}: chromaticities are out of range")
        if self._area < 1e-3:
            raise ValueError(f"{self.name}: the primaries do not form a triangle")
        if min(self._luminances) <= 0:
            raise ValueError(f"{self.name}: the white point is outside of the gamut")

    @property
    def primaries(self) -> tuple[Chromaticity, Chromaticity, Chromaticity]:
        return (self.red, self.green, self.blue)

    @property
    def _area(self) -> float:
        (rx, ry), (gx, gy), (bx, by) = self.primaries
        return abs((gx - rx) * (by - ry) - (bx - rx) * (gy - ry)) / 2

    @cached_property
    def _luminances(self) -> Vector:
        columns = Matrix3.from_columns(point.xyz for point in self.primaries)
        return columns.inverse().apply(self.white.xyz)

    @cached_property
    def to_xyz(self) -> Matrix3:
        """Linear RGB to XYZ, relative to the white point of the space."""
        columns = Matrix3.from_columns(point.xyz for point in self.primaries)
        return columns @ Matrix3.diagonal(self._luminances)

    @cached_property
    def to_d50(self) -> Matrix3:
        """Linear RGB to XYZ, adapted to the profile connection space."""
        return adaptation(self.white.xyz, D50_XYZ) @ self.to_xyz


_BLUE = Chromaticity(0.15, 0.06)
_P3 = (Chromaticity(0.68, 0.32), Chromaticity(0.265, 0.69), _BLUE)

SRGB = ColorSpace("sRGB", Chromaticity(0.64, 0.33), Chromaticity(0.30, 0.60), _BLUE)
ADOBE_RGB = ColorSpace("Adobe RGB", Chromaticity(0.64, 0.33), Chromaticity(0.21, 0.71), _BLUE)
DISPLAY_P3 = ColorSpace("Display P3", *_P3)
DCI_P3 = ColorSpace("DCI-P3", *_P3, Chromaticity(0.314, 0.351))
REC_2020 = ColorSpace(
    "Rec. 2020",
    Chromaticity(0.708, 0.292),
    Chromaticity(0.170, 0.797),
    Chromaticity(0.131, 0.046),
)
