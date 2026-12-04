"""Validated, atomic JSON settings storage."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.core.errors import SettingsError
from app.core.paths import get_app_data_dir

SETTINGS_SCHEMA_VERSION = 1
SUPPORTED_LANGUAGES = {"my", "en"}
SUPPORTED_THEMES = {"system", "light", "dark"}


@dataclass(slots=True)
class AppSettings:
    """User preferences. Defaults keep the app Myanmar-first and offline."""

    schema_version: int = SETTINGS_SCHEMA_VERSION
    language: str = "my"
    theme: str = "system"
    recent_files_limit: int = 20
    remember_recent_files: bool = True
    output_directory: str | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AppSettings":
        language = raw.get("language", "my")
        theme = raw.get("theme", "system")
        recent_limit = raw.get("recent_files_limit", 20)
        remember_recent = raw.get("remember_recent_files", True)
        output_directory = raw.get("output_directory")
        schema_version = raw.get("schema_version", SETTINGS_SCHEMA_VERSION)

        if not isinstance(language, str) or language not in SUPPORTED_LANGUAGES:
            raise SettingsError(f"Unsupported language setting: {language!r}")
        if not isinstance(theme, str) or theme not in SUPPORTED_THEMES:
            raise SettingsError(f"Unsupported theme setting: {theme!r}")
        if isinstance(recent_limit, bool) or not isinstance(recent_limit, int):
            raise SettingsError("recent_files_limit must be an integer")
        if not 0 <= recent_limit <= 100:
            raise SettingsError("recent_files_limit must be between 0 and 100")
        if not isinstance(remember_recent, bool):
            raise SettingsError("remember_recent_files must be a boolean")
        if output_directory is not None and not isinstance(output_directory, str):
            raise SettingsError("output_directory must be a string or null")
        if (
            isinstance(schema_version, bool)
            or not isinstance(schema_version, int)
            or schema_version != SETTINGS_SCHEMA_VERSION
        ):
            raise SettingsError(
                f"Unsupported settings schema version: {schema_version!r}"
            )

        return cls(
            schema_version=schema_version,
            language=language,
            theme=theme,
            recent_files_limit=recent_limit,
            remember_recent_files=remember_recent,
            output_directory=output_directory,
        )


class SettingsStore:
    """Load and save settings using an atomic replace in the same directory."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else get_app_data_dir() / "settings.json"

    def load(self) -> AppSettings:
        if not self.path.exists():
            return AppSettings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SettingsError(f"Could not read settings file: {self.path}") from exc
        if not isinstance(raw, dict):
            raise SettingsError("Settings file must contain a JSON object")
        return AppSettings.from_dict(raw)

    def save(self, settings: AppSettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = self.path.with_name(self.path.name + ".tmp")
        try:
            payload = json.dumps(
                asdict(settings), ensure_ascii=False, indent=2, sort_keys=True
            )
            with temporary_path.open("w", encoding="utf-8", newline="\n") as stream:
                stream.write(payload)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_path, self.path)
        except OSError as exc:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise SettingsError(f"Could not save settings file: {self.path}") from exc
