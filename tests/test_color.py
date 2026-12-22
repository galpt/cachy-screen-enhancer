import pytest

from cse.color import (
    ADOBE_RGB, D50_XYZ, DCI_P3, DISPLAY_P3, REC_2020, SRGB, Chromaticity, ColorSpace,
    Matrix3,
)
from cse.gamut import GamutScore, coverage, volume
from cse.transfer import DeepShadowCurve, PowerCurve, SrgbCurve


def test_srgb_matrix_matches_the_standard():
    published = Matrix3((
        (0.4124, 0.3576, 0.1805), (0.2126, 0.7152, 0.0722), (0.0193, 0.1192, 0.9505)))
    assert SRGB.to_xyz.distance(published) < 1e-4


@pytest.mark.parametrize("space", [SRGB, ADOBE_RGB, DISPLAY_P3, DCI_P3, REC_2020])
def test_white_adapts_to_d50(space):
    assert space.to_d50.apply((1, 1, 1)) == pytest.approx(D50_XYZ, abs=1e-12)


def test_inverse():
    assert (SRGB.to_xyz @ SRGB.to_xyz.inverse()).distance(Matrix3.identity()) < 1e-12
    with pytest.raises(ValueError):
        Matrix3(((1, 2, 3), (2, 4, 6), (0, 0, 1))).inverse()


@pytest.mark.parametrize("red, white", [
    ((0.3, 0.6), (0.3127, 0.329)),  # Two identical primaries.
    ((0.0, 0.0), (0.3127, 0.329)),
    ((0.64, 0.33), (0.7, 0.2)),  # White outside of the triangle.
])
def test_impossible_spaces_are_rejected(red, white):
    with pytest.raises(ValueError):
        ColorSpace("bad", Chromaticity(*red), SRGB.green, SRGB.blue, Chromaticity(*white))


def test_volumes_match_displaycal():
    assert volume(SRGB) == pytest.approx(833675, rel=0.002)
    assert volume(ADOBE_RGB) == pytest.approx(1209986, rel=0.002)
    assert volume(DCI_P3) == pytest.approx(1176953, rel=0.002)


def test_coverages_match_displaycal():
    # Figures of ArgyllCMS, which DisplayCAL uses.
    assert coverage(SRGB, ADOBE_RGB) == pytest.approx(0.6889, abs=0.015)
    assert coverage(SRGB, DCI_P3) == pytest.approx(0.7083, abs=0.015)
    assert coverage(DISPLAY_P3, ADOBE_RGB) == pytest.approx(0.8704, abs=0.015)


def test_wide_gamut_covers_every_standard():
    score = GamutScore.of(REC_2020)
    assert min(score.srgb, score.adobe_rgb, score.dci_p3) > 0.999


def test_srgb_curve_is_reversible():
    curve = SrgbCurve()
    for level in range(256):
        assert curve.encode(curve.decode(level / 255)) == pytest.approx(level / 255, abs=1e-6)


def test_deep_shadows():
    curve, gamma = DeepShadowCurve(), PowerCurve(2.2)
    levels = [255 * gamma.encode(curve.decode(level / 255)) for level in range(256)]
    assert (levels[0], levels[255]) == (0, pytest.approx(255))
    assert all(low < high for low, high in zip(levels, levels[1:]))
    # Version 1 showed these levels, apart from its fault below level 24.
    shown = [levels[level] for level in (24, 32, 64, 128, 192)]
    assert shown == pytest.approx([16.80, 26.09, 61.74, 129.00, 193.38], abs=0.02)


def test_transfer_functions():
    curve = SrgbCurve()
    assert curve.decode(0.5) == pytest.approx(0.21404, abs=1e-5)
    assert curve.decode(0.04045) == pytest.approx(curve.decode(0.0404501), abs=1e-6)
    assert (curve.decode(-1), curve.decode(2)) == (0, 1)
    assert PowerCurve(2.2).encode(PowerCurve(2.2).decode(0.3)) == pytest.approx(0.3)
    with pytest.raises(ValueError):
        PowerCurve(0.5)
