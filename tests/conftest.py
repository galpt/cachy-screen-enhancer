"""Shared test data."""

import pytest


def make_edid(
    points=(573, 348, 358, 584, 164, 123, 321, 337), gamma=0x78, name=b"LEN156FHD\n",
):
    """Build an EDID block from ten-bit chromaticity values."""
    block = bytearray(128)
    block[:8] = bytes.fromhex("00ffffffffffff00")
    block[0x17] = gamma
    low = 0
    for index, value in enumerate(points):
        low |= (value & 3) << (14 - 2 * index)
        block[0x1B + index] = value >> 2
    block[0x19:0x1B] = low.to_bytes(2, "big")
    block[0x36:0x39] = b"\x01\x02\x03"
    block[0x48:0x4D] = b"\0\0\0\xfe\0"
    block[0x4D:0x5A] = name.ljust(13)[:13]
    block[127] = -sum(block) % 256
    return bytes(block)


@pytest.fixture
def edid():
    return make_edid()
