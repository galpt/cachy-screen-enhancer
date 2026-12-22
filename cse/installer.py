"""Installation of profiles, and the way back to the previous settings."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .kwin import ColorSettings, Display, KWin, KWinError, ProfileSource, Tradeoff
from .legacy import LegacyVersion
from .paths import user_directory

_PREFIX = "cachy-screen-enhancer-"


class SettingsArchive:
    """Keeps the settings that a display had before its first correction."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def save(self, display: Display, settings: ColorSettings) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        content = {
            "source": settings.source.value,
            "profile": settings.profile,
            "tradeoff": settings.tradeoff.value,
            "intensity": settings.intensity,
        }
        path = self._path(display)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(content, indent=2) + "\n")
        temporary.replace(path)

    def load(self, display: Display) -> ColorSettings:
        """Return the saved settings, or those of an unconfigured display."""
        try:
            content = json.loads(self._path(display).read_text())
            settings = ColorSettings(
                ProfileSource(content["source"]),
                str(content["profile"]),
                Tradeoff(content["tradeoff"]),
                # The first builds of version 2 did not save this value.
                int(content.get("intensity", 0)),
            )
        except (OSError, ValueError, KeyError, TypeError):
            return ColorSettings(ProfileSource.SRGB, "", Tradeoff.EFFICIENCY)
        if settings.profile and not Path(settings.profile).is_file():
            return settings.without_profile()
        return settings

    def discard(self, display: Display) -> None:
        self._path(display).unlink(missing_ok=True)
        if self._directory.is_dir() and not any(self._directory.iterdir()):
            self._directory.rmdir()

    def _path(self, display: Display) -> Path:
        return self._directory / f"{display.uuid}.json"


class Installer:
    """Installs one profile per display and removes it again."""

    def __init__(self, kwin: KWin, profiles: Path, archive: SettingsArchive,
                 legacy: LegacyVersion) -> None:
        self._kwin = kwin
        self._profiles = profiles
        self._archive = archive
        self._legacy = legacy

    @classmethod
    def for_user(cls, kwin: KWin, legacy: LegacyVersion) -> Installer:
        profiles = user_directory("XDG_DATA_HOME", ".local/share") / "icc"
        state = user_directory("XDG_STATE_HOME", ".local/state") / "cachy-screen-enhancer"
        return cls(kwin, profiles, SettingsArchive(state), legacy)

    def is_installed(self, display: Display) -> bool:
        """Whether the display uses a profile of this program."""
        settings = display.settings
        return (
            settings is not None
            and settings.source is ProfileSource.ICC
            and self._is_own(Path(settings.profile))
        )

    def install(self, display: Display, profile: bytes, tradeoff: Tradeoff) -> Path:
        """Install a profile and return its path."""
        if display.obstacle:
            raise KWinError(f"{display.name}: {display.obstacle}")
        is_first = not self.is_installed(display)
        if is_first:
            self._archive.save(display, self._previous(display.settings))
        # KWin reads a file again only if its path changes, hence the digest.
        digest = hashlib.sha256(profile).hexdigest()[:12]
        path = self._profiles / f"{_PREFIX}{display.uuid}-{digest}.icc"
        self._profiles.mkdir(parents=True, exist_ok=True)
        path.write_bytes(profile)
        settings = ColorSettings(ProfileSource.ICC, str(path), tradeoff)
        try:
            self._kwin.configure(display.name, settings)
        except KWinError:
            if str(path) != display.settings.profile:
                path.unlink()
            if is_first:
                self._archive.discard(display)
            self._kwin.configure(display.name, display.settings)
            raise
        self._delete_profiles(display, keep=path)
        return path

    def remove(self, display: Display) -> ColorSettings:
        """Restore the settings from before the installation and return them."""
        if not self.is_installed(display):
            raise KWinError(f"{display.name}: no correction is installed")
        settings = self._archive.load(display)
        self._kwin.configure(display.name, settings)
        self._delete_profiles(display)
        self._archive.discard(display)
        return settings

    def _previous(self, settings: ColorSettings) -> ColorSettings:
        # Profiles of this program do not outlive the installation, so there is
        # no way back to them. The same goes for those of version 1.
        is_temporary = self._is_own(Path(settings.profile)) or self._legacy.is_used(settings)
        return settings.without_profile() if is_temporary else settings

    def _is_own(self, path: Path) -> bool:
        return path.parent == self._profiles and path.name.startswith(_PREFIX)

    def _delete_profiles(self, display: Display, keep: Path | None = None) -> None:
        for path in self._profiles.glob(f"{_PREFIX}{display.uuid}-*.icc"):
            if path != keep:
                path.unlink()
