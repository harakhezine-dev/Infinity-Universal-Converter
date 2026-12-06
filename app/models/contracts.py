"""Shared, UI-independent contracts for conversion workflows."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping
from uuid import uuid4


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _validate_aware_datetime(value: datetime | None, field_name: str) -> None:
    if value is not None:
        if not isinstance(value, datetime):
            raise ValueError(f"{field_name} must be a datetime or None")
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{field_name} must be timezone-aware")


@dataclass(frozen=True, slots=True)
class FileFormat:
    """Describes a supported file format independently of its engine."""

    format_id: str
    extensions: tuple[str, ...]
    description: str = ""
    mime_types: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        format_id = self.format_id.strip().lower()
        if not format_id or any(
            char in format_id for char in ("/", "\\", " ", ".")
        ):
            raise ValueError("Invalid format_id")

        extensions = tuple(
            extension.strip().lower()
            for extension in self.extensions
        )
        if not extensions:
            raise ValueError("At least one extension is required")

        normalized_extensions = tuple(
            extension if extension.startswith(".") else f".{extension}"
            for extension in extensions
        )

        if any(
            extension == "."
            or "/" in extension
            or "\\" in extension
            or " " in extension
            for extension in normalized_extensions
        ):
            raise ValueError("Invalid file extension")

        mime_types = tuple(item.strip().lower() for item in self.mime_types)

        object.__setattr__(self, "format_id", format_id)
        object.__setattr__(self, "extensions", normalized_extensions)
        object.__setattr__(self, "mime_types", mime_types)

    def matches_path(self, path: Path | str) -> bool:
        """Return whether a filename has one of this format's extensions."""
        filename = Path(path).name.lower()
        return any(filename.endswith(ext) for ext in self.extensions)


class JobStatus(str, Enum):
    """Lifecycle states shared by conversion jobs."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class ConversionProgress:
    """A progress snapshot suitable for UI and background workers."""

    percentage: float
    message: str = ""
    completed_units: int | None = None
    total_units: int | None = None

    def __post_init__(self) -> None:
        if isinstance(self.percentage, bool) or not isinstance(
            self.percentage, (int, float)
        ):
            raise ValueError("percentage must be a number")

        if not 0 <= self.percentage <= 100:
            raise ValueError("percentage must be between 0 and 100")

        if self.completed_units is not None and self.completed_units < 0:
            raise ValueError("completed_units cannot be negative")

        if self.total_units is not None and self.total_units < 0:
            raise ValueError("total_units cannot be negative")

        if (
            self.completed_units is not None
            and self.total_units is not None
            and self.completed_units > self.total_units
        ):
            raise ValueError("completed_units cannot exceed total_units")


@dataclass(frozen=True, slots=True)
class ConversionJob:
    """Immutable job description and lifecycle snapshot."""

    input_path: Path
    output_path: Path
    job_id: str = field(default_factory=lambda: str(uuid4()))
    status: JobStatus = JobStatus.PENDING
    progress: ConversionProgress = field(
        default_factory=lambda: ConversionProgress(0)
    )
    created_at: datetime = field(default_factory=_utc_now)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error_message: str | None = None
    options: Mapping[str, Any] = field(default_factory=dict)
    additional_input_paths: tuple[Path, ...] = ()

    def __post_init__(self) -> None:
        input_path = Path(self.input_path)
        output_path = Path(self.output_path)

        if isinstance(self.additional_input_paths, (str, bytes)):
            raise ValueError("additional_input_paths must be a sequence of paths")
        try:
            additional_inputs = tuple(
                Path(item) for item in self.additional_input_paths
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("additional_input_paths must contain filesystem paths") from exc
        if len(additional_inputs) > 50:
            raise ValueError("A job may use at most 51 input files")
        resolved_inputs = {
            path.resolve(strict=False)
            for path in (input_path, *additional_inputs)
        }
        if len(resolved_inputs) != 1 + len(additional_inputs):
            raise ValueError("Input paths must be unique")
        if output_path.resolve(strict=False) in resolved_inputs:
            raise ValueError("Input and output paths must be different")

        if not self.job_id.strip():
            raise ValueError("job_id cannot be empty")

        if not isinstance(self.status, JobStatus):
            raise ValueError("status must be a JobStatus")

        if not isinstance(self.progress, ConversionProgress):
            raise ValueError("progress must be ConversionProgress")

        if not isinstance(self.options, Mapping):
            raise ValueError("options must be a mapping")

        _validate_aware_datetime(self.created_at, "created_at")
        _validate_aware_datetime(self.started_at, "started_at")
        _validate_aware_datetime(self.finished_at, "finished_at")

        if self.started_at and self.started_at < self.created_at:
            raise ValueError("started_at cannot precede created_at")

        if self.finished_at and self.finished_at < self.created_at:
            raise ValueError("finished_at cannot precede created_at")

        if self.error_message is not None and not isinstance(
            self.error_message, str
        ):
            raise ValueError("error_message must be a string or None")

        object.__setattr__(self, "input_path", input_path)
        object.__setattr__(self, "output_path", output_path)
        object.__setattr__(self, "additional_input_paths", additional_inputs)
        object.__setattr__(
            self, "options", MappingProxyType(dict(self.options))
        )
