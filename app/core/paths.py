"""Portable application data paths."""

from __future__ import annotations

import os
from pathlib import Path

from app.core.identity import APP_DATA_DIRECTORY_NAME

APP_DIRECTORY_NAME = APP_DATA_DIRECTORY_NAME


def get_app_data_dir() -> Path:
    """Return and create the per-user data directory.

    Windows uses LOCALAPPDATA (falling back to APPDATA). Other systems use
    XDG_DATA_HOME or the standard ~/.local/share location.
    """
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
    else:
        base = os.environ.get("XDG_DATA_HOME")
        root = Path(base) if base else Path.home() / ".local" / "share"

    data_dir = root / APP_DIRECTORY_NAME
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir
