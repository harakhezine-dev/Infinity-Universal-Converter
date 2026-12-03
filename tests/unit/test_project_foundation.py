import sys
import tomllib
from pathlib import Path
from types import ModuleType

from app.main import main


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
