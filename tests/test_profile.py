"""Follows colors through a profile the way KWin does."""

import shutil
import struct
import subprocess

import pytest
from conftest import make_edid

from cse.color import (
    ADOBE_RGB, D50_XYZ, DISPLAY_P3, REC_2020, SRGB, Chromaticity, ColorSpace, Matrix3,
    adaptation,
)
from cse.correction import GamutCorrection, ScanoutCorrection, WhitePoint
from cse.gamut import GamutScore
from cse.icc import EncodedSpace, Profile
from cse.panel import Panel
from cse.transfer import DeepShadowCurve, PowerCurve, SrgbCurve

SPACES = [SRGB, DISPLAY_P3, ADOBE_RGB, REC_2020]
TONES = [PowerCurve(2.2), PowerCurve(2.4), SrgbCurve(), DeepShadowCurve()]
KWIN_GAMMA = 2.2


class KWinModel:
    """KWin 6.8 with a profile, followed by a panel."""

    def __init__(self, data, panel):
        self._panel = panel
        tags = self._tags(data)
        chad = self._matrix(tags[b"chad"][8:])
        columns = [struct.unpack(">3i", tags[name][8:20]) for name in (b"rXYZ", b"gXYZ", b"bXYZ")]
        native = chad.inverse() @ Matrix3.from_columns(columns)
        white = native.apply((1, 1, 1))
        self._declared = native
        self._scale = 1 / white[1]
        mhc2 = tags[b"MHC2"]
        size, _, _, matrix, *curves = struct.unpack(">I2i4I", mhc2[8:36])
        rows = struct.unpack(">12i", mhc2[matrix:matrix + 48])
        self._mhc2 = Matrix3([value / 65536 for value in rows[start:start + 3]]
                             for start in (0, 4, 8))
        self._curves = [
            [value / 65536 for value in
             struct.unpack(f">{size}i", mhc2[start + 8:start + 8 + 4 * size])]
            for start in curves
        ]

    @staticmethod
    def _tags(data):
        count, = struct.unpack(">I", data[128:132])
        records = (struct.unpack(">4sII", data[132 + 12 * i:144 + 12 * i]) for i in range(count))
        return {name: data[start:start + size] for name, start, size in records}

    @staticmethod
    def _matrix(data):
        values = struct.unpack(">9i", data[:36])
        return Matrix3([value / 65536 for value in values[start:start + 3]]
                       for start in (0, 3, 6))

    def show(self, rgb):
        """Return the XYZ that the panel emits for an sRGB signal."""
        linear = tuple(value ** KWIN_GAMMA for value in rgb)
        white = self._declared.apply((1, 1, 1))
        adapted = adaptation(SRGB.white.xyz, tuple(value * self._scale for value in white))
        to_declared = self._declared.inverse() @ adapted @ SRGB.to_xyz
        linear = tuple(value / self._scale for value in to_declared.apply(linear))
        pipeline = self._declared.inverse() @ self._mhc2 @ self._declared
        signal = tuple(
            min(max(value, 0), 1) ** (1 / KWIN_GAMMA) for value in pipeline.apply(linear))
        driven = [self._look_up(curve, value) for curve, value in zip(self._curves, signal)]
        return self._panel.space.to_xyz.apply(map(self._panel.response.decode, driven))

    @staticmethod
    def _look_up(curve, value):
        position = value * (len(curve) - 1)
        index = min(int(position), len(curve) - 2)
        return curve[index] + (curve[index + 1] - curve[index]) * (position - index)


@pytest.fixture
def panel(edid):
    return Panel.from_edid(edid, "eDP-1")


def build(correction, panel):
    score = GamutScore.of(correction.declared)
    return Profile("Test", correction.calibrate(panel), score.metadata).serialize()


@pytest.mark.parametrize("space", SPACES)
def test_colors_within_the_panel_are_exact(space, panel):
    profile = build(GamutCorrection(space, PowerCurve(2.2), WhitePoint.D65), panel)
    model = KWinModel(profile, panel)
    white = model.show((1, 1, 1))[1]
    for rgb in [(1, 1, 1), (.5, .5, .5), (.1, .1, .1), (.7, .6, .5), (.4, .5, .6), (.5, .6, .4)]:
        shown = [value / white for value in model.show(rgb)]
        wanted = SRGB.to_xyz.apply(value ** 2.2 for value in rgb)
        assert shown == pytest.approx(wanted, abs=3e-4)


@pytest.mark.parametrize("tone", TONES)
@pytest.mark.parametrize("make", [
    lambda tone, white: ScanoutCorrection(tone, white),
    lambda tone, white: GamutCorrection(REC_2020, tone, white),
])
@pytest.mark.parametrize("white", WhitePoint)
def test_grays_follow_the_tone_curve(tone, make, white, panel):
    model = KWinModel(build(make(tone, white), panel), panel)
    goal = SRGB.white if white is WhitePoint.D65 else panel.space.white
    top = model.show((1, 1, 1))[1]
    for level in range(5, 256, 10):
        x, y, z = model.show((level / 255,) * 3)
        assert y / top == pytest.approx(tone.decode(level / 255), rel=0.01, abs=1e-5)
        assert (x / (x + y + z), y / (x + y + z)) == pytest.approx(goal, abs=5e-4)


@pytest.mark.parametrize("tone, first", [*((tone, 0) for tone in TONES[:3]), (TONES[3], 4)])
@pytest.mark.parametrize("white", WhitePoint)
def test_shadows_stay_distinct(tone, first, white, panel):
    curves = ScanoutCorrection(tone, white).calibrate(panel).curves
    for curve in curves:
        assert curve[0] == 0
        steps = [KWinModel._look_up(curve, level / 255) for level in range(first, 256)]
        ten_bit = [round(value * 1023) for value in steps]
        assert all(low < high for low, high in zip(ten_bit, ten_bit[1:]))


def test_native_white_keeps_full_brightness(panel):
    for curve in ScanoutCorrection(PowerCurve(2.2), WhitePoint.NATIVE).calibrate(panel).curves:
        assert curve[-1] == pytest.approx(1, abs=1e-9)


def test_wide_panels_are_supported():
    # A Rec. 2020 panel, whose primaries lie outside of every common standard.
    panel = Panel.from_edid(make_edid((725, 299, 174, 816, 134, 47, 320, 337)), "DP-1")
    model = KWinModel(build(GamutCorrection(SRGB, PowerCurve(2.2), WhitePoint.D65), panel), panel)
    top = model.show((1, 1, 1))[1]
    for rgb in [(1, 0, 0), (0, 1, 0), (0, 0, 1)]:
        shown = [value / top for value in model.show(rgb)]
        assert shown == pytest.approx(SRGB.to_xyz.apply(rgb), abs=1e-3)


@pytest.mark.parametrize("space", SPACES)
def test_rounding_stays_below_the_tolerance_of_kwin(space):
    # KWin skips a conversion if it is this close to the identity.
    tolerance = 1e-5
    encoded = EncodedSpace(space)
    from_d50 = encoded.adaptation.inverse()
    points = [Chromaticity.from_xyz(from_d50.apply(xyz)) for xyz in (*encoded.colorants, D50_XYZ)]
    conversion = ColorSpace("decoded", *points).to_xyz.inverse() @ space.to_xyz
    assert conversion.distance(Matrix3.identity()) < tolerance


@pytest.mark.parametrize("space", SPACES)
def test_profiles_are_deterministic_and_well_formed(space, panel):
    correction = GamutCorrection(space, PowerCurve(2.2), WhitePoint.D65)
    data = build(correction, panel)
    assert data == build(correction, panel)
    assert struct.unpack(">I", data[:4])[0] == len(data)
    assert (data[8:12], data[36:40]) == (b"\x02\x40\0\0", b"acsp")


@pytest.mark.skipif(not shutil.which("iccgamut"), reason="ArgyllCMS is not installed")
def test_argyll_measures_the_declared_gamut(panel, tmp_path):
    path = tmp_path / "test.icc"
    path.write_bytes(build(GamutCorrection(REC_2020, PowerCurve(2.2), WhitePoint.D65), panel))
    output = subprocess.run(
        ["iccgamut", "-v", "-ir", "-ff", "-d10", str(path)],
        capture_output=True, text=True, check=True).stdout
    size = float(output.split("Total volume of gamut is")[1].split()[0])
    assert size == pytest.approx(1858689, rel=0.001)
