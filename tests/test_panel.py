import pytest
from conftest import make_edid

from cse.color import SRGB
from cse.panel import Panel


def test_reads_a_panel(edid):
    panel = Panel.from_edid(edid, "eDP-1")
    assert (panel.name, panel.is_described) == ("LEN156FHD", True)
    assert panel.response.exponent == pytest.approx(2.2)
    assert panel.space.red == (573 / 1024, 348 / 1024)
    assert panel.space.white == (321 / 1024, 337 / 1024)


@pytest.mark.parametrize("damage", [
    lambda edid: b"", lambda edid: edid[:100], lambda edid: b"\1" + edid[1:],
    lambda edid: edid[:-1] + bytes([edid[-1] ^ 1]),
])
def test_unusable_edid_falls_back_to_srgb(edid, damage):
    panel = Panel.from_edid(damage(edid), "DP-1")
    assert (panel.name, panel.space, panel.is_described) == ("DP-1", SRGB, False)


@pytest.mark.parametrize("points", [(0,) * 8, (512,) * 8, (573, 348) * 4])
def test_meaningless_chromaticities_fall_back_to_srgb(points):
    panel = Panel.from_edid(make_edid(points), "DP-1")
    assert (panel.name, panel.space, panel.is_described) == ("LEN156FHD", SRGB, False)


@pytest.mark.parametrize("stored, gamma", [(0xFF, 2.2), (0x00, 2.2), (0x8C, 2.4)])
def test_gamma(stored, gamma):
    panel = Panel.from_edid(make_edid(gamma=stored), "DP-1")
    assert panel.response.exponent == pytest.approx(gamma)


def test_name_without_text_uses_the_connector():
    assert Panel.from_edid(make_edid(name=b"\n"), "DP-1").name == "DP-1"
