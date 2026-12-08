"""Validated, atomic JSON settings storage."""

from __future__ import annotations

import json
import os
import stat
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.core.errors import SettingsError
from app.core.paths import get_app_data_dir

SETTINGS_SCHEMA_VERSION = 1
MAX_SETTINGS_BYTES = 1024 * 1024
SUPPORTED_LANGUAGES = {"my", "en"}
SUPPORTED_THEMES = {"system", "light", "dark"}


@dataclass(slots=True)
class AppSettings:
    """User preferences. Defaults keep the app Myanmar-first and offline."""

    schema_version: int = SETTINGS_SCHEMA_VERSION
    language: str = "my"
    theme: str = "system"
    reduce_motion: bool = False
    recent_files_limit: int = 20
    remember_recent_files: bool = True
    output_directory: str | None = None
    job_history_limit: int = 2000
    job_history_retention_days: int = 0

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AppSettings":
        language = raw.get("language", "my")
        theme = raw.get("theme", "system")
        reduce_motion = raw.get("reduce_motion", False)
        recent_limit = raw.get("recent_files_limit", 20)
        remember_recent = raw.get("remember_recent_files", True)
        output_directory = raw.get("output_directory")
        schema_version = raw.get("schema_version", SETTINGS_SCHEMA_VERSION)
        job_history_limit = raw.get("job_history_limit", 2000)
        job_history_retention_days = raw.get("job_history_retention_days", 0)

        if not isinstance(language, str) or language not in SUPPORTED_LANGUAGES:
            raise SettingsError(f"Unsupported language setting: {language!r}")
        if not isinstance(theme, str) or theme not in SUPPORTED_THEMES:
            raise SettingsError(f"Unsupported theme setting: {theme!r}")
        if not isinstance(reduce_motion, bool):
            raise SettingsError("reduce_motion must be a boolean")
        if isinstance(recent_limit, bool) or not isinstance(recent_limit, int):
            raise SettingsError("recent_files_limit must be an integer")
        if not 0 <= recent_limit <= 100:
            raise SettingsError("recent_files_limit must be between 0 and 100")
        if not isinstance(remember_recent, bool):
            raise SettingsError("remember_recent_files must be a boolean")
        if output_directory is not None and not isinstance(output_directory, str):
            raise SettingsError("output_directory must be a string or null")
        if (
            isinstance(job_history_limit, bool)
            or not isinstance(job_history_limit, int)
            or not 100 <= job_history_limit <= 10000
        ):
            raise SettingsError(
                "job_history_limit must be an integer between 100 and 10000"
            )
        if (
            isinstance(job_history_retention_days, bool)
            or not isinstance(job_history_retention_days, int)
            or not 0 <= job_history_retention_days <= 3650
        ):
            raise SettingsError(
                "job_history_retention_days must be an integer between 0 and 3650"
            )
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
            reduce_motion=reduce_motion,
            recent_files_limit=recent_limit,
            remember_recent_files=remember_recent,
            output_directory=output_directory,
            job_history_limit=job_history_limit,
            job_history_retention_days=job_history_retention_days,
        )


class SettingsStore:
    """Load and save settings without following links or predictable temp paths."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else get_app_data_dir() / "settings.json"

    @staticmethod
    def _is_regular_non_reparse(info: os.stat_result) -> bool:
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        return (
            stat.S_ISREG(info.st_mode)
            and not (getattr(info, "st_file_attributes", 0) & reparse_flag)
        )

    @staticmethod
    def _same_identity(left: os.stat_result, right: os.stat_result) -> bool:
        return bool(left.st_ino and right.st_ino) and (
            left.st_dev,
            left.st_ino,
        ) == (right.st_dev, right.st_ino)

    @staticmethod
    def _same_snapshot(before: os.stat_result, after: os.stat_result) -> bool:
        """Compare stable file metadata across a descriptor open/read.

        Windows reports st_ctime as file creation time (and its lstat/fstat
        precision may differ), unlike POSIX where it is metadata-change time.
        On Windows, identity + size + mtime are used; POSIX additionally checks
        ctime to detect metadata changes while reading.
        """
        if (
            not SettingsStore._same_identity(before, after)
            or before.st_size != after.st_size
            or getattr(before, "st_mtime_ns", None)
            != getattr(after, "st_mtime_ns", None)
        ):
            return False
        if os.name != "nt":
            return (
                getattr(before, "st_ctime_ns", None)
                == getattr(after, "st_ctime_ns", None)
            )
        return True

    def load(self) -> AppSettings:
        try:
            try:
                expected = self.path.lstat()
            except FileNotFoundError:
                return AppSettings()

            if not self._is_regular_non_reparse(expected):
                raise SettingsError(
                    "Settings path must be a regular non-symlink file"
                )
            if not expected.st_ino or expected.st_size > MAX_SETTINGS_BYTES:
                raise SettingsError(
                    "Settings file identity is unavailable or its size exceeds the limit"
                )

            flags = (
                os.O_RDONLY
                | getattr(os, "O_BINARY", 0)
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0)
            )
            descriptor = os.open(self.path, flags)
            try:
                with os.fdopen(descriptor, "rb") as stream:
                    descriptor = -1
                    opened = os.fstat(stream.fileno())
                    if (
                        not self._is_regular_non_reparse(opened)
                        or not self._same_snapshot(expected, opened)
                    ):
                        raise SettingsError(
                            "Settings file changed or is unsafe while opening"
                        )

                    payload = stream.read(MAX_SETTINGS_BYTES + 1)
                    if len(payload) > MAX_SETTINGS_BYTES:
                        raise SettingsError("Settings file exceeds the 1 MiB size limit")

                    after = os.fstat(stream.fileno())
                    if (
                        not self._same_snapshot(opened, after)
                        or len(payload) != after.st_size
                    ):
                        raise SettingsError(
                            "Settings file changed while it was being read"
                        )
            finally:
                if descriptor >= 0:
                    os.close(descriptor)

            try:
                raw = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise SettingsError(
                    f"Could not decode settings file: {self.path}"
                ) from exc

            if not isinstance(raw, dict):
                raise SettingsError("Settings file must contain a JSON object")
            return AppSettings.from_dict(raw)
        except SettingsError:
            raise
        except (OSError, RuntimeError, ValueError) as exc:
            raise SettingsError(f"Could not safely read settings file: {self.path}") from exc

    def save(self, settings: AppSettings) -> None:
        if not isinstance(settings, AppSettings):
            raise SettingsError("settings must be an AppSettings instance")

        temporary_path: Path | None = None
        descriptor: int | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            parent_info = self.path.parent.lstat()
            reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            if (
                not stat.S_ISDIR(parent_info.st_mode)
                or getattr(parent_info, "st_file_attributes", 0) & reparse_flag
                or not parent_info.st_ino
            ):
                raise SettingsError(
                    "Settings directory must be a real directory with a stable identity"
                )

            try:
                current_target = self.path.lstat()
            except FileNotFoundError:
                current_target = None
            if (
                current_target is not None
                and not self._is_regular_non_reparse(current_target)
            ):
                raise SettingsError(
                    "Settings destination must not be a symlink, reparse point or special file"
                )

            payload = json.dumps(
                asdict(settings), ensure_ascii=False, indent=2, sort_keys=True
            ) + "\n"
            encoded = payload.encode("utf-8")
            if len(encoded) > MAX_SETTINGS_BYTES:
                raise SettingsError("Settings payload exceeds the 1 MiB size limit")

            descriptor, raw_path = tempfile.mkstemp(
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                dir=self.path.parent,
            )
            temporary_path = Path(raw_path)
            with os.fdopen(
                descriptor,
                "w",
                encoding="utf-8",
                newline="\n",
            ) as stream:
                descriptor = None
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())

            parent_after = self.path.parent.stat()
            if not self._same_identity(parent_info, parent_after):
                raise SettingsError(
                    "Settings directory changed while writing the temporary file"
                )

            os.replace(temporary_path, self.path)
            temporary_path = None
        except SettingsError:
            raise
        except (OSError, RuntimeError, ValueError) as exc:
            raise SettingsError(f"Could not safely save settings file: {self.path}") from exc
        finally:
            if descriptor is not None:
                os.close(descriptor)
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    pass
