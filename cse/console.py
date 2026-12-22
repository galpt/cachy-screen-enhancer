"""Text output and questions."""

from __future__ import annotations

import os
import sys
from typing import Iterable, Sequence

from .options import Choice


class Cancelled(Exception):
    """The user left a question unanswered or declined."""


class Console:
    """Prints aligned text and asks questions."""

    _BOLD = "1"
    _DIM = "2"
    _GREEN = "32"
    _RED = "31"

    def __init__(self) -> None:
        self._has_color = sys.stdout.isatty() and "NO_COLOR" not in os.environ

    def heading(self, text: str) -> None:
        print(f"\n{self._style(text, self._BOLD)}")

    def line(self, text: str = "") -> None:
        print(text)

    def success(self, text: str) -> None:
        print(f"\n{self._style('Done.', self._GREEN)} {text}")

    def error(self, text: str) -> None:
        print(f"{self._style('Error:', self._RED)} {text}", file=sys.stderr)

    def table(self, rows: Iterable[tuple[str, str]]) -> None:
        rows = list(rows)
        width = max(len(label) for label, _ in rows)
        for label, value in rows:
            print(f"  {label:<{width}}  {value}")

    def choose(self, title: str, choices: Sequence[Choice]) -> Choice:
        """Ask for one of several choices, the first of which is the default."""
        self.heading(title)
        width = max(len(choice.title) for choice in choices)
        for number, choice in enumerate(choices, 1):
            summary = self._style(choice.summary, self._DIM)
            print(f"  {number}) {choice.title:<{width}}  {summary}")
        while True:
            answer = self._ask(f"Choice [1-{len(choices)}, q to quit] (1): ").lower()
            if answer in ("q", "quit"):
                raise Cancelled
            if not answer:
                return choices[0]
            if answer.isascii() and answer.isdigit() and 1 <= int(answer) <= len(choices):
                return choices[int(answer) - 1]
            print(f"  Enter a number from 1 to {len(choices)}.")

    def confirm(self, question: str) -> None:
        """Ask for consent, and raise an exception if it is refused."""
        while True:
            answer = self._ask(f"\n{question} [Y/n]: ").lower()
            if answer in ("", "y", "yes"):
                return
            if answer in ("n", "no", "q", "quit"):
                raise Cancelled
            print("  Enter y or n.")

    @staticmethod
    def _ask(prompt: str) -> str:
        try:
            return input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            raise Cancelled from None

    def _style(self, text: str, code: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self._has_color else text
