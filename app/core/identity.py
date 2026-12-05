"""Stable application identity shared by UI and Windows packaging."""

from pathlib import Path

APP_SHORT_NAME = "IUC"
APP_DISPLAY_NAME = "Infinity Universal Converter"
APP_ORGANIZATION_NAME = "Aung Myint Mo"

# Keep this stable across upgrades so settings and user data are preserved.
APP_DATA_DIRECTORY_NAME = "InfinityUniversalConverter"

# Windows packaging should use these exact names for the binary and shortcut.
APP_EXECUTABLE_NAME = "IUC"
APP_SHORTCUT_NAME = "IUC"
APP_INSTALLER_NAME = "IUC-Setup"

APP_ICON_PATH = Path(__file__).resolve().parents[1] / "assets" / "iuc.svg"
