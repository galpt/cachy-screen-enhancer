"""Physical properties of a panel, as its EDID describes them."""

from __future__ import annotations

from dataclasses import dataclass

from .color import SRGB, Chromaticity, ColorSpace
from .transfer import PowerCurve

_HEADER = bytes.fromhex("00ffffffffffff00")
_BLOCK_SIZE = 128
_GAMMA = 0x17
_CHROMATICITY = 0x19
_DESCRIPTORS = range(0x36, 0x7E, 18)
_NAME_TAGS = (0xFC, 0xFE)
_DEFAULT_GAMMA = 2.2


@dataclass(frozen=True)
class Panel:
    """The gamut and the response of a panel."""

    name: str
    space: ColorSpace
    response: PowerCurve
    is_described: bool

    @classmethod
    def from_edid(cls, edid: bytes, fallback_name: str) -> Panel:
        """Read a panel from its EDID, or assume sRGB if that is unusable."""
        block = edid[:_BLOCK_SIZE]
        if len(block) < _BLOCK_SIZE or block[:8] != _HEADER or sum(block) % 256:
            return cls(fallback_name, SRGB, PowerCurve(_DEFAULT_GAMMA), False)
        name = cls._read_name(block) or fallback_name
        try:
            space, is_described = cls._read_space(block), True
        except ValueError:
            space, is_described = SRGB, False
        return cls(name, space, cls._read_response(block), is_described)

    @staticmethod
    def _read_name(block: bytes) -> str:
        texts = {}
        for start in _DESCRIPTORS:
            descriptor = block[start:start + 18]
            if descriptor[:3] == b"\0\0\0":
                text = descriptor[5:].split(b"\n")[0].decode("ascii", "replace")
                texts.setdefault(descriptor[3], "".join(filter(str.isprintable, text)).strip())
        return next((texts[tag] for tag in _NAME_TAGS if texts.get(tag)), "")

    @staticmethod
    def _read_response(block: bytes) -> PowerCurve:
        # 0xFF means that the gamma is stored elsewhere. Zero would be a gamma
        # of one, which some displays send in place of an unknown value.
        stored = block[_GAMMA]
        return PowerCurve(_DEFAULT_GAMMA if stored in (0x00, 0xFF) else stored / 100 + 1)

    @staticmethod
    def _read_space(block: bytes) -> ColorSpace:
        # Ten-bit fractions: two bytes of low bits, then eight bytes of high bits.
        low = int.from_bytes(block[_CHROMATICITY:_CHROMATICITY + 2])
        high = block[_CHROMATICITY + 2:_CHROMATICITY + 10]
        values = [
            (byte << 2 | low >> (14 - 2 * index) & 3) / 1024
            for index, byte in enumerate(high)
        ]
        points = [Chromaticity(*values[index:index + 2]) for index in range(0, 8, 2)]
        return ColorSpace("panel", *points)
