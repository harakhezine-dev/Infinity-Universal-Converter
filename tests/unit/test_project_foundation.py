import sys
import tomllib
from pathlib import Path
from types import ModuleType

from app.main import main
from app.core.identity import (
    APP_DATA_DIRECTORY_NAME,
    APP_DISPLAY_NAME,
    APP_EXECUTABLE_NAME,
    APP_INSTALLER_NAME,
    APP_SHORTCUT_NAME,
    APP_SHORT_NAME,
)


def test_application_entry_point(monkeypatch):
    # Mock the GUI launcher so this test does not require PySide6.
    fake_application = ModuleType("app.ui.application")
    fake_application.run = lambda argv=None: 0

    monkeypatch.setitem(
        sys.modules,
        "app.ui.application",
        fake_application,
    )

    assert main([]) == 0


def test_project_version():
    # Read source metadata without requiring an installed package.
    project_root = Path(__file__).resolve().parents[2]

    with (project_root / "pyproject.toml").open("rb") as file:
        config = tomllib.load(file)

    assert config["project"]["version"] == "3.0.0"


def test_application_identity_is_stable_for_windows_packaging():
    assert APP_SHORT_NAME == "IUC"
    assert APP_DISPLAY_NAME == "Infinity Universal Converter"
    assert APP_EXECUTABLE_NAME == "IUC"
    assert APP_SHORTCUT_NAME == "IUC"
    assert APP_INSTALLER_NAME == "IUC-Setup"
    assert APP_DATA_DIRECTORY_NAME == "InfinityUniversalConverter"
