"""Command-line interface."""

from __future__ import annotations

import argparse
import os
import shlex
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .console import Cancelled, Console
from .gamut import GamutScore
from .icc import Profile
from .installer import Installer
from .kwin import Display, KWin, KWinError, ProfileSource, Tradeoff
from .legacy import LegacyVersion
from .options import Choice, CorrectionBuilder, Menu

_PROGRAM = "cachy-screen-enhancer"


class Application:
    """Carries out what the command line asks for."""

    def __init__(self, options: argparse.Namespace, console: Console,
                 kwin: KWin, installer: Installer, legacy: LegacyVersion) -> None:
        self._options = options
        self._console = console
        self._kwin = kwin
        self._installer = installer
        self._legacy = legacy

    def run(self) -> None:
        self._console.line(f"{_PROGRAM} {__version__}")
        if self._options.status:
            self._show_status()
        elif self._options.remove:
            self._remove()
        else:
            self._apply()

    def _apply(self) -> None:
        self._kwin.require_support()
        display = self._select_display()
        if display.obstacle:
            raise KWinError(f"{display.name}: {display.obstacle}")
        builder = self._select_correction()
        correction = builder.build()
        score = GamutScore.of(correction.declared)
        self._show_summary(display, builder, score, correction.allows_scanout)
        if not self._options.yes:
            self._console.confirm("Apply this correction?")
        description = f"{display.panel.name} ({correction.declared.name}, {builder[Menu.TONE].title})"
        profile = Profile(description, correction.calibrate(display.panel), score.metadata)
        tradeoff = Tradeoff.EFFICIENCY if correction.allows_scanout else Tradeoff.ACCURACY
        path = self._installer.install(display, profile.serialize(), tradeoff)
        self._console.success(f"The correction of {display.name} is active and survives a restart.")
        self._console.table((
            ("Profile", str(path)),
            ("Undo", f"{shlex.quote(sys.argv[0])} --remove"),
        ))
        self._remove_legacy()

    def _select_display(self) -> Display:
        if self._options.display:
            return self._kwin.display(self._options.display)
        displays = self._kwin.displays()
        if not displays:
            raise KWinError("no display is enabled")
        if len(displays) == 1:
            return displays[0]
        if self._options.yes:
            raise KWinError("there are several displays, choose one with --display")
        choices = [
            Choice(display.name, display.name, self._describe(display), display)
            for display in displays
        ]
        return self._console.choose("Display", choices).value

    def _select_correction(self) -> CorrectionBuilder:
        builder = CorrectionBuilder()
        # The mode decides which of the other menus apply, so it comes first.
        self._select(builder, Menu.MODE)
        for menu in builder.menus:
            if menu is not Menu.MODE:
                self._select(builder, menu)
        if Menu.STANDARD not in builder.menus and self._options.standard:
            raise ValueError("--standard has no effect in the performance mode")
        return builder

    def _select(self, builder: CorrectionBuilder, menu: Menu) -> None:
        key = getattr(self._options, menu.key)
        if key:
            builder[menu] = menu.find(key)
        elif not self._options.yes:
            builder[menu] = self._console.choose(menu.title, menu.choices)

    def _show_summary(
        self, display: Display, builder: CorrectionBuilder, score: GamutScore,
        can_scan_out: bool,
    ) -> None:
        legacy = [("Version 1", "found, will be removed")] if self._has_legacy() else []
        self._console.heading("Summary")
        self._console.table((
            ("Display", f"{display.name}, {display.panel.name}"),
            *((menu.title, builder[menu].title) for menu in builder.menus),
            ("Direct scanout", "available" if can_scan_out else "unavailable"),
            ("DisplayCAL profile score", str(score)),
            ("Panel by its EDID", self._describe_panel(display)),
            *legacy,
        ))

    def _show_status(self) -> None:
        displays = self._kwin.displays()
        if not displays:
            self._console.line("No display is enabled.")
        for display in displays:
            self._console.heading(display.name)
            self._console.table((
                ("Panel", display.panel.name),
                ("Panel by its EDID", self._describe_panel(display)),
                ("Correction", "on" if self._installer.is_installed(display) else "off"),
                ("Color profile", self._describe_profile(display)),
            ))
        if self._has_legacy():
            self._console.line("\nVersion 1 is still present. Applying a correction removes it.")

    def _remove(self) -> None:
        if self._options.display:
            displays = [self._kwin.display(self._options.display)]
        else:
            displays = [
                display for display in self._kwin.displays()
                if self._installer.is_installed(display)
            ]
        has_legacy = not self._options.display and self._has_legacy()
        if not displays and not has_legacy:
            self._console.line("No correction is installed.")
        for display in displays:
            self._installer.remove(display)
            self._console.success(f"The previous settings of {display.name} are restored.")
        if has_legacy:
            self._remove_legacy()

    def _has_legacy(self) -> bool:
        is_used = any(self._legacy.is_used(display.settings) for display in self._kwin.displays())
        return is_used or bool(self._legacy.files or self._legacy.system_files)

    def _remove_legacy(self) -> None:
        if not self._has_legacy():
            return
        displays = self._legacy.remove(self._kwin)
        self._console.success("Version 1 and its files are removed.")
        for display in displays:
            self._console.line(f"  {display.name} used version 1 and is not corrected any more.")
        if self._legacy.system_files:
            self._console.line("  Some of its files belong to root. This command deletes them:")
            self._console.line(f"  sudo rm {shlex.join(map(str, self._legacy.system_files))}")

    def _describe(self, display: Display) -> str:
        state = "corrected" if self._installer.is_installed(display) else "not corrected"
        return f"{display.panel.name}, {state}"

    @staticmethod
    def _describe_panel(display: Display) -> str:
        if not display.panel.is_described:
            return "no usable data, so sRGB is assumed"
        return str(GamutScore.of(display.panel.space))

    @staticmethod
    def _describe_profile(display: Display) -> str:
        settings = display.settings
        if settings is None:
            return "not supported"
        if settings.source is ProfileSource.ICC:
            return Path(settings.profile).name or "none"
        return settings.source.value


def _create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=_PROGRAM,
        description="Correct the colors and shadows of a display on KDE Plasma. "
                    "Without options, every choice is made in a menu.",
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--status", action="store_true", help="show the state of every display")
    action.add_argument("--remove", action="store_true",
                        help="restore the settings from before the correction")
    parser.add_argument("--display", metavar="NAME", help="display to act on, such as DP-1")
    for menu in Menu:
        parser.add_argument(f"--{menu.key}", choices=menu.keys,
                            help=f"{menu.title.lower()}, instead of asking")
    parser.add_argument("--yes", action="store_true",
                        help="ask nothing and use the defaults for all other choices")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(arguments: Sequence[str] | None = None) -> int:
    options = _create_parser().parse_args(arguments)
    console = Console()
    if os.geteuid() == 0:
        console.error("run this program as the user of the desktop, without sudo")
        return 1
    kwin, legacy = KWin.for_user(), LegacyVersion.for_user()
    installer = Installer.for_user(kwin, legacy)
    try:
        Application(options, console, kwin, installer, legacy).run()
    except Cancelled:
        console.line("Cancelled, nothing was changed.")
        return 130
    except (KWinError, OSError, ValueError) as error:
        console.error(str(error))
        return 1
    return 0
