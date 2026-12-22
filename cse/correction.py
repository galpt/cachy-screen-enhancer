"""Corrections, which turn the choices of the user into matrices and curves."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

from .color import SRGB, ColorSpace, Matrix3, adaptation
from .panel import Panel
from .transfer import TransferFunction

CURVE_SIZE = 4096


class WhitePoint(Enum):
    """White points that a correction can aim for."""

    NATIVE = "native"
    D65 = "d65"


@dataclass(frozen=True)
class Calibration:
    """What KWin does to the picture after it has composited it.

    The matrix acts on linear light in XYZ. The curves act on the signal that
    is sent to the panel, one for each channel.
    """

    declared: ColorSpace
    tone: TransferFunction
    matrix: Matrix3
    curves: tuple[tuple[float, ...], ...]


class Correction(ABC):
    """Makes a panel behave like a color space, as far as its method allows."""

    def __init__(self, declared: ColorSpace, tone: TransferFunction, white: WhitePoint) -> None:
        self._declared = declared
        self._tone = tone
        self._white = white

    @property
    def declared(self) -> ColorSpace:
        """The color space that the corrected display presents to applications."""
        return self._declared

    @property
    @abstractmethod
    def allows_scanout(self) -> bool:
        """Whether KWin can still show fullscreen windows without compositing."""

    def calibrate(self, panel: Panel) -> Calibration:
        mixing = self._mixing(panel)
        drive = mixing.apply((1, 1, 1))
        gains = tuple(value / max(drive) for value in drive)
        # The curves carry the gains, so that gray stays neutral at every level.
        balanced = Matrix3.diagonal(tuple(1 / value for value in drive)) @ mixing
        return Calibration(
            self._declared,
            self._tone,
            self._matrix(balanced),
            tuple(self._curve(panel, gain) for gain in gains),
        )

    @abstractmethod
    def _matrix(self, balanced: Matrix3) -> Matrix3:
        """Return the correction in XYZ for a mixing matrix that preserves white."""

    def _mixing(self, panel: Panel) -> Matrix3:
        """Return the matrix from the declared color space to the panel."""
        target = self._declared.to_xyz
        if self._white is WhitePoint.NATIVE:
            target = adaptation(self._declared.white.xyz, panel.space.white.xyz) @ target
        return panel.space.to_xyz.inverse() @ target

    def _curve(self, panel: Panel, gain: float) -> tuple[float, ...]:
        return tuple(
            panel.response.encode(gain * self._tone.decode(index / (CURVE_SIZE - 1)))
            for index in range(CURVE_SIZE)
        )


class ScanoutCorrection(Correction):
    """Corrects tone and white point, which the gamma table of any GPU can do."""

    def __init__(self, tone: TransferFunction, white: WhitePoint) -> None:
        super().__init__(SRGB, tone, white)

    @property
    def allows_scanout(self) -> bool:
        return True

    def _matrix(self, balanced: Matrix3) -> Matrix3:
        return Matrix3.identity()


class GamutCorrection(Correction):
    """Corrects tone, white point and gamut, which needs a matrix."""

    @property
    def allows_scanout(self) -> bool:
        return False

    def _matrix(self, balanced: Matrix3) -> Matrix3:
        # KWin wraps the matrix in the conversion of the declared space to XYZ
        # and back, so the inverse of that conversion is applied here.
        to_xyz = self._declared.to_xyz
        return to_xyz @ balanced @ to_xyz.inverse()
