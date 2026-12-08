import json

import pytest

from app.core.errors import SettingsError
from app.core.settings import AppSettings, SettingsStore


def test_default_settings_are_myanmar_first():
    settings = AppSettings()
    assert settings.language == "my"
    assert settings.theme == "system"
    assert settings.reduce_motion is False


def test_settings_round_trip_preserves_myanmar(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    expected = AppSettings(language="my", theme="dark", reduce_motion=True, recent_files_limit=5)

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


def _create_symlink_or_skip(link, target):
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlink creation is unavailable: {exc}")


def test_settings_load_rejects_symlink(tmp_path):
    target = tmp_path / "outside.json"
    target.write_text(json.dumps({"language": "en"}), encoding="utf-8")
    settings_path = tmp_path / "settings.json"
    _create_symlink_or_skip(settings_path, target)

    with pytest.raises(SettingsError, match="regular non-symlink"):
        SettingsStore(settings_path).load()

    assert target.read_text(encoding="utf-8") == json.dumps({"language": "en"})


def test_settings_save_rejects_symlink_destination(tmp_path):
    target = tmp_path / "outside.json"
    original = json.dumps({"language": "en"})
    target.write_text(original, encoding="utf-8")
    settings_path = tmp_path / "settings.json"
    _create_symlink_or_skip(settings_path, target)

    with pytest.raises(SettingsError, match="symlink"):
        SettingsStore(settings_path).save(AppSettings(language="my"))

    assert target.read_text(encoding="utf-8") == original
    assert settings_path.is_symlink()


def test_settings_save_does_not_follow_predictable_legacy_temp_symlink(tmp_path):
    target = tmp_path / "outside.json"
    original = "do-not-overwrite"
    target.write_text(original, encoding="utf-8")
    legacy_temp = tmp_path / "settings.json.tmp"
    _create_symlink_or_skip(legacy_temp, target)
    store = SettingsStore(tmp_path / "settings.json")
    expected = AppSettings(language="my", theme="dark")

    store.save(expected)

    assert target.read_text(encoding="utf-8") == original
    assert legacy_temp.is_symlink()
    assert store.load() == expected



def test_job_history_limit_round_trip(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    expected = AppSettings(language="en", job_history_limit=5000)

    store.save(expected)

    assert store.load() == expected
    assert store.load().job_history_limit == 5000


@pytest.mark.parametrize("value", [True, False, 0, 99, 10001, "500"])
def test_invalid_job_history_limit_is_rejected(value):
    with pytest.raises(SettingsError, match="job_history_limit"):
        AppSettings.from_dict({"job_history_limit": value})


@pytest.mark.parametrize("value", [0, 1, "true", None])
def test_invalid_reduce_motion_setting_is_rejected(value):
    with pytest.raises(SettingsError, match="reduce_motion"):
        AppSettings.from_dict({"reduce_motion": value})


def test_job_history_age_retention_round_trip_is_opt_in(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    expected = AppSettings(
        language="my",
        job_history_limit=4000,
        job_history_retention_days=365,
    )

    store.save(expected)

    assert store.load() == expected
    assert store.load().job_history_retention_days == 365


@pytest.mark.parametrize("value", [True, -1, 3651, "30", None])
def test_invalid_job_history_age_retention_is_rejected(value):
    with pytest.raises(SettingsError, match="job_history_retention_days"):
        AppSettings.from_dict({"job_history_retention_days": value})
