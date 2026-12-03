import json

import pytest

from app.core.errors import SettingsError
from app.core.settings import AppSettings, SettingsStore


def test_default_settings_are_myanmar_first():
    settings = AppSettings()
    assert settings.language == "my"
    assert settings.theme == "system"


def test_settings_round_trip_preserves_myanmar(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    expected = AppSettings(language="my", theme="dark", recent_files_limit=5)

    store.save(expected)

    assert store.load() == expected
    assert "my" in (tmp_path / "settings.json").read_text(encoding="utf-8")


def test_invalid_language_is_rejected(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"language": "xx"}), encoding="utf-8")

    with pytest.raises(SettingsError):
        SettingsStore(path).load()


def test_corrupt_json_is_rejected(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{broken", encoding="utf-8")

    with pytest.raises(SettingsError):
        SettingsStore(path).load()
