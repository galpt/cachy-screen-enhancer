"""Directories of the user."""

import os
from pathlib import Path


def user_directory(variable: str, default: str) -> Path:
    value = os.environ.get(variable, "")
    # The XDG specification demands that relative paths are ignored.
    return Path(value) if value.startswith("/") else Path.home() / default
