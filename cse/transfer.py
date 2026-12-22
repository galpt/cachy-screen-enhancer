"""Transfer functions, which relate a signal to the light it stands for."""

from __future__ import annotations

from abc import ABC, abstractmethod


class TransferFunction(ABC):
    """A monotonic curve that maps the range from zero to one onto itself."""

    @abstractmethod
    def _decode(self, signal: float) -> float:
        """Convert a signal within range to linear light."""

    def decode(self, signal: float) -> float:
        """Convert a signal to linear light, after limiting it to its range."""
        return self._decode(min(max(signal, 0.0), 1.0))


class PowerCurve(TransferFunction):
    """A pure power function."""

    def __init__(self, exponent: float) -> None:
        if not 1 <= exponent <= 4:
            raise ValueError(f"gamma {exponent} is outside of the range from 1 to 4")
        self._exponent = exponent

    @property
    def exponent(self) -> float:
        return self._exponent

    def _decode(self, signal: float) -> float:
        return signal ** self._exponent

    def encode(self, light: float) -> float:
        return min(max(light, 0.0), 1.0) ** (1 / self._exponent)


class SrgbCurve(TransferFunction):
    """The piecewise curve of IEC 61966-2-1."""

    def _decode(self, signal: float) -> float:
        if signal <= 0.04045:
            return signal / 12.92
        return ((signal + 0.055) / 1.055) ** 2.4

    def encode(self, light: float) -> float:
        light = min(max(light, 0.0), 1.0)
        if light <= 0.0031308:
            return light * 12.92
        return 1.055 * light ** (1 / 2.4) - 0.055


class DeepShadowCurve(TransferFunction):
    """Gamma 2.2 with the step from the sRGB curve to gamma 2.2 on top.

    Windows needs this step in HDR mode to arrive at gamma 2.2. A desktop that
    starts from gamma 2.2 gets darker shadows and nearly the same midtones.
    """

    def __init__(self) -> None:
        self._power = PowerCurve(2.2)
        self._srgb = SrgbCurve()

    def _decode(self, signal: float) -> float:
        return self._power.decode(self._srgb.encode(self._power.decode(signal)))
