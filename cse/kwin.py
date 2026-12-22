"""Access to the displays of a running KWin session."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path

from .panel import Panel
from .paths import user_directory

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_OUTPUT = re.compile(r"^Output: \d+ (?P<name>\S+) (?P<uuid>\S+)$")
_VERSION = re.compile(r"(\d+)\.(\d+)")
_DRM = Path("/sys/class/drm")
_TIMEOUT = 20


class KWinError(Exception):
    """KWin is missing, is too old or did not do what it was asked to."""


class ProfileSource(Enum):
    """Where KWin takes the description of a display from."""

    SRGB = "sRGB"
    ICC = "ICC"
    EDID = "EDID"


class Tradeoff(Enum):
    """Whether KWin favors precision or direct scanout."""

    EFFICIENCY = "preferEfficiency"
    ACCURACY = "preferAccuracy"


@dataclass(frozen=True)
class ColorSettings:
    """The settings of a display that a correction changes."""

    source: ProfileSource
    profile: str
    tradeoff: Tradeoff
    # How far KWin stretches sRGB colors towards the gamut of the profile, in
    # percent. It is known only from a file, so it does not count in comparisons.
    intensity: int = field(default=0, compare=False)

    def without_profile(self) -> ColorSettings:
        """Return the same settings, except that no profile is needed."""
        is_lost = self.source is ProfileSource.ICC
        return replace(
            self, source=ProfileSource.SRGB if is_lost else self.source, profile="")


@dataclass(frozen=True)
class Display:
    """An enabled display and its color settings."""

    name: str
    uuid: str
    settings: ColorSettings | None
    is_wide: bool
    panel: Panel

    @property
    def obstacle(self) -> str:
        """The reason why KWin would not use a profile, or an empty string."""
        if self.settings is None:
            return "KWin does not support ICC profiles on this display"
        if self.is_wide:
            return "HDR or wide color gamut is on, and KWin applies SDR profiles only without them"
        return ""


class KWin:
    """Reads and changes the settings of displays through ``kscreen-doctor``."""

    # The first release that applies the matrix of the MHC2 tag as intended.
    MINIMUM_VERSION = (6, 7)

    def __init__(self, drm: Path, configuration: Path) -> None:
        self._drm = drm
        self._configuration = configuration

    @classmethod
    def for_user(cls) -> KWin:
        return cls(_DRM, user_directory("XDG_CONFIG_HOME", ".config") / "kwinoutputconfig.json")

    def require_support(self) -> None:
        """Raise an error if this version of KWin cannot apply a correction."""
        match = _VERSION.search(self._run("kwin_wayland", "--version"))
        if not match:
            raise KWinError("the version of KWin could not be determined")
        if tuple(map(int, match.groups())) < self.MINIMUM_VERSION:
            needed = ".".join(map(str, self.MINIMUM_VERSION))
            raise KWinError(f"KWin {match[0]} is too old, version {needed} or later is required")

    def displays(self) -> list[Display]:
        """Return the enabled displays."""
        blocks: list[tuple[re.Match[str], list[str]]] = []
        for line in _ANSI.sub("", self._run("kscreen-doctor", "--outputs")).splitlines():
            if match := _OUTPUT.match(line):
                blocks.append((match, []))
            elif blocks:
                blocks[-1][1].append(line.strip())
        return [
            self._parse(match["name"], match["uuid"], lines)
            for match, lines in blocks
            if "enabled" in lines
        ]

    def display(self, name: str) -> Display:
        """Return one enabled display."""
        displays = self.displays()
        for display in displays:
            if display.name == name:
                return display
        names = ", ".join(display.name for display in displays) or "none"
        raise KWinError(f"there is no enabled display {name} (available: {names})")

    def configure(self, name: str, settings: ColorSettings) -> None:
        """Change the settings of a display, and check that KWin accepted them."""
        prefix = f"output.{name}."
        self._run(
            "kscreen-doctor",
            f"{prefix}iccprofile.{settings.profile}",
            f"{prefix}colorProfileSource.{settings.source.value}",
            f"{prefix}colorPowerTradeoff.{settings.tradeoff.value}",
            f"{prefix}sdrGamut.{settings.intensity}",
        )
        if self.display(name).settings != settings:
            raise KWinError(f"KWin did not accept the color settings of {name}")

    def _parse(self, name: str, uuid: str, lines: list[str]) -> Display:
        fields = dict(line.split(": ", 1) for line in lines if ": " in line)
        wide = (fields.get("HDR"), fields.get("Wide Color Gamut"))
        return Display(
            name,
            uuid,
            self._parse_settings(fields, self._read_intensity(uuid)),
            "enabled" in wide,
            Panel.from_edid(self._read_edid(name), name),
        )

    @staticmethod
    def _parse_settings(fields: dict[str, str], intensity: int) -> ColorSettings | None:
        profile = fields.get("ICC profile", "incapable")
        if profile == "incapable":
            return None
        is_accurate = fields.get("Color power preference") == "prefer accuracy"
        try:
            source = ProfileSource(fields.get("Color profile source"))
        except ValueError as error:
            raise KWinError("the output of kscreen-doctor was not understood") from error
        return ColorSettings(
            source,
            "" if profile == "none" else profile,
            Tradeoff.ACCURACY if is_accurate else Tradeoff.EFFICIENCY,
            intensity,
        )

    def _read_intensity(self, uuid: str) -> int:
        """Return a setting that kscreen-doctor can change, but does not print."""
        try:
            sections = json.loads(self._configuration.read_text())
            return next(
                round(output["sdrGamutWideness"] * 100)
                for section in sections if section["name"] == "outputs"
                for output in section["data"] if output.get("uuid") == uuid
            )
        except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
            return 0

    def _read_edid(self, name: str) -> bytes:
        """Return the EDID of a connector, or nothing if it is not certain."""
        found = set()
        for path in self._drm.glob(f"card*-{name}/edid"):
            try:
                found.add(path.read_bytes())
            except OSError:
                continue
        found.discard(b"")
        # Two graphics cards may each have a connector of the same name.
        return found.pop() if len(found) == 1 else b""

    @staticmethod
    def _run(*command: str) -> str:
        environment = {**os.environ, "LC_ALL": "C.UTF-8"}
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, errors="surrogateescape",
                timeout=_TIMEOUT, env=environment, check=False,
            )
        except FileNotFoundError as error:
            raise KWinError(f"{command[0]} was not found, so this is not KDE Plasma") from error
        except subprocess.TimeoutExpired as error:
            raise KWinError(f"{command[0]} did not answer") from error
        if result.returncode:
            reason = result.stderr.strip().splitlines()
            detail = f": {reason[-1]}" if reason else ""
            raise KWinError(f"{command[0]} failed, is this a Plasma Wayland session?{detail}")
        return result.stdout
