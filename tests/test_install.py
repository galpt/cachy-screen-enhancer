"""Runs the program against a simulated KWin."""

import json

import re

import pytest
from conftest import make_edid

from cse import cli, legacy
from cse.kwin import KWin
from cse.options import CorrectionBuilder, Menu

STATE = {
    "HDR": "disabled", "Wide Color Gamut": "disabled", "ICC profile": "none",
    "Color profile source": "EDID",
    "Color power preference": "prefer efficiency and performance",
}
FIELDS = {"iccprofile": "ICC profile", "colorProfileSource": "Color profile source",
          "colorPowerTradeoff": "Color power preference"}
TRADEOFFS = {"preferEfficiency": "prefer efficiency and performance",
             "preferAccuracy": "prefer accuracy"}


class FakeKWin(KWin):
    def __init__(self, drm, outputs):
        super().__init__(drm, drm / "kwinoutputconfig.json")
        self.outputs = {name: dict(STATE) for name in outputs}
        self.intensities = {}
        self.version = "kwin 6.8.4"
        self.is_deaf = False
        for name in outputs:
            self.set_intensity(name, 0)

    def set_intensity(self, name, percent):
        self.intensities[name] = percent
        self._configuration.write_text(json.dumps([
            {"name": "outputs", "data": [
                {"uuid": f"uuid-{key}", "sdrGamutWideness": value / 100}
                for key, value in self.intensities.items()]},
            {"name": "setups", "data": []},
        ]))

    def _run(self, *command):
        if command[0] == "kwin_wayland":
            return self.version
        if command[1:] != ("--outputs",):
            for argument in command[1:]:
                self._configure(argument)
        return "".join(
            f"\x1b[01;32mOutput: \x1b[0;0m{number} {name} uuid-{name}\n\tenabled\n\tHDR: x\n"
            + "".join(f"\t\x1b[01;33m{key}: \x1b[0;0m{value}\n" for key, value in state.items())
            for number, (name, state) in enumerate(self.outputs.items(), 1)
        ) + "Output: 9 DP-9 uuid-9\n\tdisabled\n"

    def _configure(self, argument):
        name, key, value = re.fullmatch(r"output\.([^.]+)\.(\w+)\.(.*)", argument).groups()
        if self.is_deaf:
            return
        if key == "sdrGamut":
            self.set_intensity(name, int(value))
        else:
            self.outputs[name][FIELDS[key]] = TRADEOFFS.get(value, value) or "none"


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    def create(*names):
        for name in names:
            directory = tmp_path / "drm" / f"card1-{name}"
            directory.mkdir(parents=True)
            (directory / "edid").write_bytes(make_edid())
        kwin = FakeKWin(tmp_path / "drm", names)
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
        monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
        monkeypatch.setattr(cli.KWin, "for_user", lambda: kwin)
        monkeypatch.setattr(legacy, "_CHECKOUT", tmp_path / "checkout")
        monkeypatch.setattr(legacy, "_SYSTEM_PROFILES", tmp_path / "system")
        monkeypatch.setattr(cli.os, "geteuid", lambda: 1000)
        return kwin
    return create


def answer(monkeypatch, *answers):
    replies = iter(answers)

    def reply(_):
        try:
            return next(replies)
        except StopIteration:
            raise EOFError from None
    monkeypatch.setattr("builtins.input", reply)


def files(tmp_path):
    return sorted(path for path in tmp_path.rglob("*") if path.suffix in (".icc", ".json")
                  and path.name != "kwinoutputconfig.json")


def test_install_and_remove_restore_everything(desktop, tmp_path):
    kwin = desktop("eDP-1")
    before = dict(kwin.outputs["eDP-1"])
    assert cli.main(["--yes"]) == 0
    first = kwin.outputs["eDP-1"]["ICC profile"]
    assert kwin.outputs["eDP-1"]["Color power preference"] == "prefer accuracy"
    assert cli.main(["--yes", "--mode", "performance"]) == 0
    second = kwin.outputs["eDP-1"]["ICC profile"]
    assert first != second
    assert kwin.outputs["eDP-1"]["Color power preference"] == TRADEOFFS["preferEfficiency"]
    assert [str(path) for path in files(tmp_path) if path.suffix == ".icc"] == [second]
    assert cli.main(["--remove"]) == 0
    assert kwin.outputs["eDP-1"] == before
    assert not files(tmp_path)
    assert not list((tmp_path / "state").iterdir())


def test_installing_twice_keeps_the_profile(desktop, tmp_path):
    desktop("eDP-1")
    assert cli.main(["--yes"]) == cli.main(["--yes"]) == 0
    assert len(files(tmp_path)) == 2


def test_menus(desktop, monkeypatch, tmp_path, capsys):
    kwin = desktop("DP-1", "DP-2")
    answer(monkeypatch, "2", "x", "2", "3", "", "maybe", "y")
    assert cli.main([]) == 0
    output = capsys.readouterr().out
    assert "Performance" in output and "sRGB curve" in output and "Color standard" not in output
    assert kwin.outputs["DP-1"] == STATE
    assert kwin.outputs["DP-2"]["Color profile source"] == "ICC"


@pytest.mark.parametrize("answers", [["q"], [], ["", "", "", "", "n"]])
def test_cancelling_changes_nothing(desktop, monkeypatch, tmp_path, answers):
    kwin = desktop("eDP-1")
    answer(monkeypatch, *answers)
    assert cli.main([]) == 130
    assert kwin.outputs["eDP-1"] == STATE and not files(tmp_path)


@pytest.mark.parametrize("change", [
    {"HDR": "enabled"}, {"Wide Color Gamut": "enabled"}, {"ICC profile": "incapable"},
])
def test_displays_that_ignore_profiles_are_refused(desktop, tmp_path, change, capsys):
    kwin = desktop("eDP-1")
    kwin.outputs["eDP-1"].update(change)
    assert cli.main(["--yes"]) == 1
    assert "eDP-1: " in capsys.readouterr().err
    assert not files(tmp_path)


@pytest.mark.parametrize("arguments", [
    ["--yes"], ["--display", "DP-7"], ["--yes", "--display", "DP-9"], ["--remove", "--display", "DP-1"],
    ["--yes", "--display", "DP-1", "--mode", "performance", "--standard", "srgb"],
])
def test_impossible_requests_are_refused(desktop, tmp_path, arguments):
    desktop("DP-1", "DP-2")
    assert cli.main(arguments) == 1
    assert not files(tmp_path)


@pytest.mark.parametrize("version, status", [("kwin 6.6.5", 1), ("kwin 6.7.0", 0), ("?", 1)])
def test_version(desktop, version, status):
    desktop("eDP-1").version = version
    assert cli.main(["--yes"]) == status


def test_a_deaf_kwin_leaves_no_files(desktop, tmp_path):
    kwin = desktop("eDP-1")
    kwin.is_deaf = True
    assert cli.main(["--yes"]) == 1
    assert not files(tmp_path)


def test_a_missing_previous_profile_falls_back_to_srgb(desktop, tmp_path):
    kwin = desktop("eDP-1")
    kwin.outputs["eDP-1"].update({"ICC profile": "/gone.icc", "Color profile source": "ICC"})
    assert cli.main(["--yes"]) == cli.main(["--remove"]) == 0
    assert kwin.outputs["eDP-1"]["Color profile source"] == "sRGB"
    assert kwin.outputs["eDP-1"]["ICC profile"] == "none"


def test_a_damaged_archive_does_not_prevent_removal(desktop, tmp_path):
    kwin = desktop("eDP-1")
    assert cli.main(["--yes"]) == 0
    next(path for path in files(tmp_path) if path.suffix == ".json").write_text("[")
    assert cli.main(["--remove"]) == 0
    assert kwin.outputs["eDP-1"]["Color profile source"] == "sRGB"


def test_another_source_chosen_by_the_user_is_kept(desktop, tmp_path):
    kwin = desktop("eDP-1")
    assert cli.main(["--yes"]) == 0
    kwin.outputs["eDP-1"]["Color profile source"] = "EDID"
    assert cli.main(["--yes"]) == cli.main(["--remove"]) == 0
    assert kwin.outputs["eDP-1"]["Color profile source"] == "EDID"
    assert kwin.outputs["eDP-1"]["ICC profile"] == "none"
    assert not files(tmp_path)


def test_ambiguous_connectors_are_not_trusted(desktop, tmp_path):
    kwin = desktop("DP-1")
    other = tmp_path / "drm" / "card0-DP-1"
    other.mkdir()
    (other / "edid").write_bytes(make_edid(name=b"OTHER\n"))
    assert not kwin.display("DP-1").panel.is_described


def test_intensity_is_reset_and_restored(desktop):
    kwin = desktop("DP-1", "DP-2")
    kwin.set_intensity("DP-1", 29)
    kwin.set_intensity("DP-2", 50)
    assert cli.main(["--yes", "--display", "DP-1"]) == 0
    assert kwin.intensities == {"DP-1": 0, "DP-2": 50}
    assert cli.main(["--yes", "--display", "DP-1", "--mode", "performance"]) == 0
    assert cli.main(["--remove"]) == 0
    assert kwin.intensities == {"DP-1": 29, "DP-2": 50}


@pytest.mark.parametrize("content", [None, "[", "[]", "[1]", '{"name": 1}', '[{"name": "outputs"}]'])
def test_an_unreadable_intensity_counts_as_zero(desktop, content):
    kwin = desktop("DP-1")
    path = kwin._configuration
    path.unlink()
    if content is not None:
        path.write_text(content)
    assert kwin.display("DP-1").settings.intensity == 0


def test_archives_without_intensity_are_understood(desktop, tmp_path):
    kwin = desktop("eDP-1")
    assert cli.main(["--yes"]) == 0
    path = next(path for path in files(tmp_path) if path.suffix == ".json")
    content = json.loads(path.read_text())
    del content["intensity"]
    path.write_text(json.dumps(content))
    assert cli.main(["--remove"]) == 0
    assert kwin.outputs["eDP-1"]["Color profile source"] == "EDID"


def test_status_and_empty_removal(desktop, capsys):
    desktop("eDP-1")
    assert cli.main(["--status"]) == cli.main(["--remove"]) == 0
    output = capsys.readouterr().out
    assert "LEN156FHD" in output and "No correction is installed." in output


def test_choices_belong_to_their_menu():
    builder = CorrectionBuilder()
    with pytest.raises(ValueError):
        builder[Menu.MODE] = Menu.TONE.choices[0]
    with pytest.raises(ValueError):
        Menu.TONE.find("9")


VERSION_1 = [
    "data/icc/colord/cse_120nits_amd.icc", "data/icc/cse_80nits_nvidia.icc",
    "data/cachy-screen-enhancer/output/cse_120nits_amd_no-vcgt.icc",
    "checkout/output/cse_120nits_generic.cal", "checkout/output/test-patterns/gray-ramp.png",
    "checkout/src/cse_lib/__pycache__/gamma_math.cpython-314.pyc",
    "checkout/data/edid/card1-eDP-1_2026-06-09.bin",
]


@pytest.fixture
def version_1(tmp_path):
    for name in VERSION_1:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return str(tmp_path / VERSION_1[0])


def use_version_1(kwin, profile, *names):
    for name in names:
        kwin.outputs[name].update({
            "ICC profile": profile, "Color profile source": "ICC",
            "Color power preference": TRADEOFFS["preferEfficiency"]})


@pytest.mark.parametrize("arguments", [["--yes"], ["--remove"]])
def test_version_1_is_replaced_without_leftovers(desktop, version_1, tmp_path, arguments):
    kwin = desktop("eDP-1")
    use_version_1(kwin, version_1, "eDP-1")
    mine = [tmp_path / "data/icc/cse_mine.icc", tmp_path / "data/icc/other.icc"]
    for path in mine:
        path.touch()
    assert cli.main(arguments) == 0
    assert not any((tmp_path / name).exists() for name in VERSION_1)
    assert not (tmp_path / "data/icc/colord").exists()
    assert not list((tmp_path / "checkout").iterdir())
    assert not (tmp_path / "data/cachy-screen-enhancer").exists()
    assert cli.main(["--remove"]) == 0
    assert kwin.outputs["eDP-1"]["Color profile source"] == "sRGB"
    assert kwin.outputs["eDP-1"]["ICC profile"] == "none"
    assert files(tmp_path) == mine


def test_version_1_leaves_other_displays(desktop, version_1, capsys):
    kwin = desktop("DP-1", "DP-2")
    use_version_1(kwin, version_1, "DP-1", "DP-2")
    assert cli.main(["--yes", "--display", "DP-1"]) == 0
    assert kwin.outputs["DP-1"]["Color profile source"] == "ICC"
    assert kwin.outputs["DP-2"]["Color profile source"] == "sRGB"
    assert "DP-2 used version 1" in capsys.readouterr().out


def test_cancelling_keeps_version_1(desktop, version_1, monkeypatch, tmp_path):
    kwin = desktop("eDP-1")
    use_version_1(kwin, version_1, "eDP-1")
    answer(monkeypatch, "q")
    assert cli.main([]) == 130
    assert kwin.outputs["eDP-1"]["ICC profile"] == version_1
    assert all((tmp_path / name).exists() for name in VERSION_1)


def test_system_files_of_version_1_are_reported(desktop, tmp_path, capsys):
    desktop("eDP-1")
    path = tmp_path / "system" / "cse_200nits_amd.icc"
    path.parent.mkdir()
    path.touch()
    assert cli.main(["--yes"]) == 0
    assert f"sudo rm {path}" in capsys.readouterr().out
    assert path.exists()
