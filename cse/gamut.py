"""Gamut volume and coverage in CIELAB, the figures that DisplayCAL reports."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from itertools import product
from typing import Iterator

from .color import ADOBE_RGB, D50_XYZ, DCI_P3, SRGB, ColorSpace, Vector

_STEPS = 28
_EXPONENT = 2.2
_TOLERANCE = 1e-6
_KNEE = 216 / 24389
_SLOPE = 24389 / 27 / 116
_LAB_SCALE = 116 * 500 * 200


def _lab_slope(ratio: float) -> float:
    """Derivative of the function that CIELAB applies to each tristimulus value."""
    return ratio ** (-2 / 3) / 3 if ratio > _KNEE else _SLOPE


@lru_cache(maxsize=None)
def _cells(space: ColorSpace) -> tuple[tuple[Vector, float], ...]:
    """Divide a gamut into cells, each with a color in XYZ and a CIELAB volume."""
    signals = [(index + 0.5) / _STEPS for index in range(_STEPS)]
    samples = [
        (signal ** _EXPONENT, _EXPONENT * signal ** (_EXPONENT - 1) / _STEPS)
        for signal in signals
    ]
    white = D50_XYZ[0] * D50_XYZ[1] * D50_XYZ[2]
    scale = _LAB_SCALE * abs(space.to_d50.determinant) / white

    def generate() -> Iterator[tuple[Vector, float]]:
        for (r, dr), (g, dg), (b, db) in product(samples, repeat=3):
            xyz = space.to_d50.apply((r, g, b))
            volume = scale * dr * dg * db
            for value, reference in zip(xyz, D50_XYZ):
                volume *= _lab_slope(value / reference)
            yield xyz, volume

    return tuple(generate())


def volume(space: ColorSpace) -> float:
    """Return the volume of a gamut in cubic CIELAB units."""
    return sum(size for _, size in _cells(space))


def coverage(space: ColorSpace, reference: ColorSpace) -> float:
    """Return the share of a reference gamut that a color space contains."""
    from_d50 = space.to_d50.inverse()
    covered = sum(
        size
        for xyz, size in _cells(reference)
        if all(-_TOLERANCE <= value <= 1 + _TOLERANCE for value in from_d50.apply(xyz))
    )
    return covered / volume(reference)


@dataclass(frozen=True)
class GamutScore:
    """Coverage of the three standards that DisplayCAL compares a profile with."""

    srgb: float
    adobe_rgb: float
    dci_p3: float
    relative_volume: float

    @classmethod
    def of(cls, space: ColorSpace) -> GamutScore:
        return cls(
            coverage(space, SRGB),
            coverage(space, ADOBE_RGB),
            coverage(space, DCI_P3),
            volume(space) / volume(SRGB),
        )

    @property
    def metadata(self) -> dict[str, str]:
        """The score under the keys that DisplayCAL reads from a profile."""
        return {
            "prefix": "GAMUT_,DATA_",
            "DATA_source": "standard",
            "GAMUT_volume": f"{self.relative_volume:.6f}",
            "GAMUT_coverage(srgb)": f"{self.srgb:.6f}",
            "GAMUT_coverage(adobe-rgb)": f"{self.adobe_rgb:.6f}",
            "GAMUT_coverage(dci-p3)": f"{self.dci_p3:.6f}",
        }

    def __str__(self) -> str:
        return (
            f"sRGB {self.srgb:.1%}, Adobe RGB {self.adobe_rgb:.1%}, "
            f"DCI-P3 {self.dci_p3:.1%}"
        )
