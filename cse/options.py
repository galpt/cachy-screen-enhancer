"""The choices that the user has, and the correction that they lead to."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .color import ADOBE_RGB, DISPLAY_P3, REC_2020, SRGB
from .correction import Correction, GamutCorrection, ScanoutCorrection, WhitePoint
from .transfer import DeepShadowCurve, PowerCurve, SrgbCurve


@dataclass(frozen=True)
class Choice:
    """One entry of a menu. The first entry of each menu is the default."""

    key: str
    title: str
    summary: str
    value: object = None


class Menu(Enum):
    """The questions that lead to a correction, in the order they are asked."""

    MODE = "mode", "Mode", (
        Choice("accuracy", "Accuracy", "corrects colors, white and shadows"),
        Choice("performance", "Performance",
               "corrects white and shadows only, fullscreen games keep direct scanout"),
    )
    STANDARD = "standard", "Color standard", (
        Choice("all", "All standards", "sRGB, Adobe RGB and DCI-P3 at once", REC_2020),
        Choice("srgb", "sRGB", "web, games and most software", SRGB),
        Choice("dci-p3", "DCI-P3", "films, phones and wide-gamut video", DISPLAY_P3),
        Choice("adobe-rgb", "Adobe RGB", "photography and print", ADOBE_RGB),
    )
    TONE = "tone", "Shadows and tone", (
        Choice("2.2", "Gamma 2.2", "natural shadows, as most content expects",
               PowerCurve(2.2)),
        Choice("2.4", "Gamma 2.4", "deeper shadows, for films in a dark room",
               PowerCurve(2.4)),
        Choice("srgb", "sRGB curve", "lighter shadows, which reveal dark detail",
               SrgbCurve()),
        Choice("deep", "Deep shadows", "much darker shadows, for looks rather than accuracy",
               DeepShadowCurve()),
    )
    WHITE = "white", "White point", (
        Choice("d65", "D65", "the white of all standards, may dim the display slightly",
               WhitePoint.D65),
        Choice("native", "Native", "the white of the panel, at full brightness",
               WhitePoint.NATIVE),
    )

    def __init__(self, key: str, title: str, choices: tuple[Choice, ...]) -> None:
        self.key = key
        self.title = title
        self.choices = choices

    @property
    def keys(self) -> list[str]:
        return [choice.key for choice in self.choices]

    def find(self, key: str) -> Choice:
        for choice in self.choices:
            if choice.key == key:
                return choice
        raise ValueError(f"{key} is not one of {', '.join(self.keys)}")


class CorrectionBuilder:
    """Collects choices one by one and builds the correction from them."""

    def __init__(self) -> None:
        self._choices = {menu: menu.choices[0] for menu in Menu}

    def __getitem__(self, menu: Menu) -> Choice:
        return self._choices[menu]

    def __setitem__(self, menu: Menu, choice: Choice) -> None:
        if choice not in menu.choices:
            raise ValueError(f"{choice.title} does not belong to the menu {menu.title}")
        self._choices[menu] = choice

    @property
    def is_accurate(self) -> bool:
        return self[Menu.MODE].key == "accuracy"

    @property
    def menus(self) -> list[Menu]:
        """The menus that matter for the chosen mode."""
        return [menu for menu in Menu if self.is_accurate or menu is not Menu.STANDARD]

    def build(self) -> Correction:
        tone, white = self[Menu.TONE].value, self[Menu.WHITE].value
        if self.is_accurate:
            return GamutCorrection(self[Menu.STANDARD].value, tone, white)
        return ScanoutCorrection(tone, white)
