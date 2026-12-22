"""ICC version 2.4 display profiles with the MHC2 tag that KWin applies."""

from __future__ import annotations

import struct
from abc import ABC, abstractmethod
from functools import cached_property
from itertools import product
from math import dist
from operator import mul
from typing import Iterable, Iterator, Mapping, Sequence

from .color import (
    D50_XYZ,
    Chromaticity,
    ColorSpace,
    Matrix3,
    Vector,
    adaptation,
)
from .correction import Calibration
from .transfer import TransferFunction

_ONE = 1 << 16
_TRC_SIZE = 4096
# KWin scales the conversion to a profile by the luminance the profile states,
# relative to that of SDR content. The same luminance keeps the scale at one.
_LUMINANCE = 80.0
_CREATED = (2026, 12, 22, 0, 0, 0)
_NO_COPYRIGHT = "No copyright, use freely"


def _fixed(value: float) -> int:
    """Convert to the s15Fixed16Number of the ICC specification."""
    number = round(value * _ONE)
    if not -(1 << 31) <= number < 1 << 31:
        raise ValueError(f"{value} cannot be stored in an ICC profile")
    return number


def _pack_fixed(values: Iterable[float]) -> bytes:
    numbers = [_fixed(value) for value in values]
    return struct.pack(f">{len(numbers)}i", *numbers)


class EncodedSpace:
    """A color space rounded to the numbers that an ICC profile can hold.

    KWin skips the conversion from sRGB, and with it compositing, only if every
    element of the conversion is within 0.00001 of the identity. Ordinary
    rounding exceeds that. The neighbors of each rounded number are therefore
    searched for the combination that reproduces the color space best.
    """

    # Also decides how viewgam, the tool behind the score of DisplayCAL, sees the
    # result. It misjudges surfaces that coincide, by up to 80 percent for some
    # ranges, while its coverage is above 98 percent with this one.
    _REACH = range(-16, 17)

    def __init__(self, space: ColorSpace) -> None:
        self._space = space

    @cached_property
    def adaptation(self) -> Matrix3:
        """The transform from the white point to D50, for the ``chad`` tag."""
        white = self._space.white.xyz
        exact = adaptation(white, D50_XYZ)
        return Matrix3(
            min(self._neighbors(row), key=lambda candidate: abs(
                sum(map(mul, candidate, white)) - target))
            for row, target in zip(exact.rows, D50_XYZ)
        )

    @cached_property
    def colorants(self) -> tuple[Vector, Vector, Vector]:
        """The adapted primaries, for the ``rXYZ``, ``gXYZ`` and ``bXYZ`` tags."""
        from_d50 = self.adaptation.inverse()
        exact = self.adaptation @ self._space.to_xyz
        return tuple(
            min(self._neighbors(column), key=lambda candidate: dist(
                Chromaticity.from_xyz(from_d50.apply(candidate)), primary))
            for column, primary in zip(exact.columns, self._space.primaries)
        )

    @classmethod
    def _neighbors(cls, values: Vector) -> Iterator[Vector]:
        """Yield the storable triplets around three values."""
        rounded = [_fixed(value) for value in values]
        for offsets in product(cls._REACH, repeat=3):
            yield tuple((value + offset) / _ONE for value, offset in zip(rounded, offsets))


class Tag(ABC):
    """One element of a profile."""

    @property
    @abstractmethod
    def signature(self) -> bytes:
        """Four-character name of the type of the tag."""

    @abstractmethod
    def _payload(self) -> bytes:
        """Content that follows the signature."""

    def serialize(self) -> bytes:
        data = self.signature + bytes(4) + self._payload()
        return data + bytes(-len(data) % 4)


class TextTag(Tag):
    signature = b"text"

    def __init__(self, text: str) -> None:
        self._text = text

    def _payload(self) -> bytes:
        return self._text.encode("ascii", "replace") + b"\0"


class DescriptionTag(TextTag):
    signature = b"desc"

    def _payload(self) -> bytes:
        text = super()._payload()
        # Empty Unicode and Macintosh descriptions have to follow.
        return struct.pack(">I", len(text)) + text + bytes(4 + 4 + 2 + 1 + 67)


class XyzTag(Tag):
    signature = b"XYZ "

    def __init__(self, xyz: Vector) -> None:
        self._xyz = xyz

    def _payload(self) -> bytes:
        return _pack_fixed(self._xyz)


class MatrixTag(Tag):
    signature = b"sf32"

    def __init__(self, matrix: Matrix3) -> None:
        self._matrix = matrix

    def _payload(self) -> bytes:
        return _pack_fixed(value for row in self._matrix.rows for value in row)


class CurveTag(Tag):
    signature = b"curv"

    def __init__(self, function: TransferFunction) -> None:
        self._function = function

    def _payload(self) -> bytes:
        values = [
            round(self._function.decode(index / (_TRC_SIZE - 1)) * 0xFFFF)
            for index in range(_TRC_SIZE)
        ]
        return struct.pack(f">I{_TRC_SIZE}H", _TRC_SIZE, *values)


class DictionaryTag(Tag):
    signature = b"dict"
    _HEADER_SIZE = 16
    _RECORD_SIZE = 16

    def __init__(self, entries: Mapping[str, str]) -> None:
        self._entries = dict(entries)

    def _payload(self) -> bytes:
        start = self._HEADER_SIZE + self._RECORD_SIZE * len(self._entries)
        records, strings = b"", b""
        for text in (text for entry in self._entries.items() for text in entry):
            data = text.encode("utf-16-be")
            records += struct.pack(">II", start + len(strings), len(data))
            strings += data + bytes(-len(data) % 4)
        return struct.pack(">II", len(self._entries), self._RECORD_SIZE) + records + strings


class Mhc2Tag(Tag):
    """The matrix and the curves of Microsoft's hardware calibration tag."""

    signature = b"MHC2"
    _HEADER_SIZE = 36
    _MATRIX_SIZE = 48

    def __init__(self, matrix: Matrix3, curves: Sequence[Sequence[float]]) -> None:
        if len(curves) != 3 or len({len(curve) for curve in curves}) != 1:
            raise ValueError("the MHC2 tag needs three curves of the same length")
        self._matrix = matrix
        self._curves = curves

    def _payload(self) -> bytes:
        size = len(self._curves[0])
        first = self._HEADER_SIZE + self._MATRIX_SIZE
        offsets = [first + index * (8 + 4 * size) for index in range(3)]
        # Luminances of zero leave those of the profile in force.
        header = struct.pack(">I2i4I", size, 0, 0, self._HEADER_SIZE, *offsets)
        matrix = _pack_fixed(value for row in self._matrix.rows for value in (*row, 0))
        curves = (b"sf32" + bytes(4) + _pack_fixed(curve) for curve in self._curves)
        return header + matrix + b"".join(curves)


class Profile:
    """An ICC display profile that carries a calibration."""

    _HEADER_SIZE = 128
    _VERSION = 0x02400000

    def __init__(
        self, description: str, calibration: Calibration, metadata: Mapping[str, str]
    ) -> None:
        self._description = description
        self._calibration = calibration
        self._metadata = metadata

    def serialize(self) -> bytes:
        tags = [(name, tag.serialize()) for name, tag in self._tags()]
        start = self._HEADER_SIZE + 4 + 12 * len(tags)
        table, body, offsets = struct.pack(">I", len(tags)), b"", {}
        for name, data in tags:
            if data not in offsets:
                offsets[data] = start + len(body)
                body += data
            table += name + struct.pack(">II", offsets[data], len(data))
        return self._header(start + len(body)) + table + body

    def _tags(self) -> list[tuple[bytes, Tag]]:
        calibration = self._calibration
        encoded = EncodedSpace(calibration.declared)
        red, green, blue = map(XyzTag, encoded.colorants)
        curve = CurveTag(calibration.tone)
        return [
            (b"desc", DescriptionTag(self._description)),
            (b"cprt", TextTag(_NO_COPYRIGHT)),
            (b"wtpt", XyzTag(D50_XYZ)),
            (b"chad", MatrixTag(encoded.adaptation)),
            (b"rXYZ", red),
            (b"gXYZ", green),
            (b"bXYZ", blue),
            (b"rTRC", curve),
            (b"gTRC", curve),
            (b"bTRC", curve),
            (b"lumi", XyzTag((0.0, _LUMINANCE, 0.0))),
            (b"meta", DictionaryTag(self._metadata)),
            (b"MHC2", Mhc2Tag(calibration.matrix, calibration.curves)),
        ]

    def _header(self, size: int) -> bytes:
        header = bytearray(self._HEADER_SIZE)
        struct.pack_into(">I4sI", header, 0, size, bytes(4), self._VERSION)
        header[12:24] = b"mntrRGB XYZ "
        struct.pack_into(">6H", header, 24, *_CREATED)
        header[36:40] = b"acsp"
        header[68:80] = _pack_fixed(D50_XYZ)
        return bytes(header)
