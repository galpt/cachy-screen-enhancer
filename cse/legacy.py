"""Removal of version 1, which wrote its files to several places."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator

from .kwin import ColorSettings, Display, KWin
from .paths import user_directory

_CHECKOUT = Path(__file__).resolve().parents[1]
_SYSTEM_PROFILES = Path("/usr/share/color/icc/colord")


class LegacyVersion:
    """What version 1 left on this computer."""

    _PROFILE = re.compile(r"cse_\d+nits_(amd|nvidia|generic)(_no-vcgt)?\.(icc|cal)")

    def __init__(self, data: Path, checkout: Path, system: Path) -> None:
        self._profiles = (data / "icc" / "colord", data / "icc")
        self._outputs = (data / "cachy-screen-enhancer" / "output", checkout / "output")
        self._code = checkout / "src"
        self._edids = checkout / "data"
        self._other_files = (
            *((output / "test-patterns", f"{name}.png")
              for output in self._outputs
              for name in ("gray-ramp", "black-crush", "gamma-comparison")),
            (self._code / "__pycache__", "cse_gen.*.pyc"),
            (self._code / "cse_lib" / "__pycache__", "*.pyc"),
            (self._edids / "edid", "card*_????-??-??.bin"),
        )
        self._system = system

    @classmethod
    def for_user(cls) -> LegacyVersion:
        data = user_directory("XDG_DATA_HOME", ".local/share")
        return cls(data, _CHECKOUT, _SYSTEM_PROFILES)

    @property
    def files(self) -> list[Path]:
        """Files that the user can delete."""
        profiles = [
            path
            for directory in (*self._profiles, *self._outputs)
            for path in self._find_profiles(directory)
        ]
        others = [
            path
            for directory, pattern in self._other_files
            for path in sorted(directory.glob(pattern))
        ]
        return profiles + others

    @property
    def system_files(self) -> list[Path]:
        """Files of the earliest releases, which only root can delete."""
        return list(self._find_profiles(self._system))

    def is_used(self, settings: ColorSettings | None) -> bool:
        return settings is not None and self._is_profile(Path(settings.profile))

    def remove(self, kwin: KWin) -> list[Display]:
        """Delete the files, and return the displays that used one of them."""
        displays = [display for display in kwin.displays() if self.is_used(display.settings)]
        for display in displays:
            kwin.configure(display.name, display.settings.without_profile())
        directories = set()
        for path in self.files:
            path.unlink()
            directories.update(path.parents)
        for directory in sorted(directories, key=lambda path: len(path.parts), reverse=True):
            if self._is_disposable(directory) and not any(directory.iterdir()):
                directory.rmdir()
        return displays

    def _is_disposable(self, directory: Path) -> bool:
        """Whether version 1 created a directory, which may be shared since."""
        roots = (
            self._profiles[0], self._outputs[0].parent, self._outputs[1],
            self._code, self._edids,
        )
        return any(directory.is_relative_to(root) for root in roots)

    def _find_profiles(self, directory: Path) -> Iterator[Path]:
        return (path for path in sorted(directory.glob("cse_*")) if self._is_profile(path))

    @classmethod
    def _is_profile(cls, path: Path) -> bool:
        return cls._PROFILE.fullmatch(path.name) is not None
