"""Stable contracts shared by all file-conversion engines."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from app.core.errors import ConversionError


def normalize_format(value: str) -> str:
    """Normalize a file extension such as '.PDF' to 'pdf'."""
    normalized = value.strip().lower().lstrip(".")
    if not normalized or any(char in normalized for char in ("/", "\\", " ")):
        raise ValueError(f"Invalid file format identifier: {value!r}")
    return normalized


@dataclass(frozen=True, slots=True)
class ConversionRequest:
    input_path: Path
    output_path: Path
    overwrite: bool = False
    options: Mapping[str, Any] = field(default_factory=dict)
    cancellation_check: Callable[[], None] | None = None
    additional_input_paths: tuple[Path, ...] = ()
    commit_start: Callable[[], None] | None = None

    def __post_init__(self) -> None:
        input_path = Path(self.input_path)
        output_path = Path(self.output_path)
        if input_path.resolve(strict=False) == output_path.resolve(strict=False):
            raise ValueError("Input and output paths must be different")
        if not isinstance(self.overwrite, bool):
            raise ValueError("overwrite must be a boolean")
        if not isinstance(self.options, Mapping):
            raise ValueError("options must be a mapping")
        if self.cancellation_check is not None and not callable(self.cancellation_check):
            raise ValueError("cancellation_check must be callable or None")
        if self.commit_start is not None and not callable(self.commit_start):
            raise ValueError("commit_start must be callable or None")
        if isinstance(self.additional_input_paths, (str, bytes)):
            raise ValueError("additional_input_paths must be a sequence of paths")
        try:
            additional_inputs = tuple(
                Path(item) for item in self.additional_input_paths
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("additional_input_paths must contain filesystem paths") from exc
        if len(additional_inputs) > 50:
            raise ValueError("A conversion may use at most 51 input files")
        resolved_inputs = {
            path.resolve(strict=False)
            for path in (input_path, *additional_inputs)
        }
        if len(resolved_inputs) != 1 + len(additional_inputs):
            raise ValueError("Input paths must be unique")
        if output_path.resolve(strict=False) in resolved_inputs:
            raise ValueError("Input and output paths must be different")
        object.__setattr__(self, "input_path", input_path)
        object.__setattr__(self, "output_path", output_path)
        object.__setattr__(self, "options", dict(self.options))
        object.__setattr__(self, "additional_input_paths", additional_inputs)

    @property
    def input_format(self) -> str:
        return normalize_format(self.input_path.suffix)

    @property
    def output_format(self) -> str:
        return normalize_format(self.output_path.suffix)


@dataclass(frozen=True, slots=True)
class ConversionResult:
    """Immutable conversion metadata with a validated byte count."""

    input_path: Path
    output_path: Path
    engine_id: str
    bytes_written: int

    def __post_init__(self) -> None:
        if (
            isinstance(self.bytes_written, bool)
            or not isinstance(self.bytes_written, int)
            or self.bytes_written < 0
        ):
            raise ValueError("bytes_written must be a non-negative integer")
        if not isinstance(self.engine_id, str) or not self.engine_id.strip():
            raise ValueError("engine_id cannot be empty")
        object.__setattr__(self, "input_path", Path(self.input_path))
        object.__setattr__(self, "output_path", Path(self.output_path))


class BaseConversionEngine(ABC):
    """Abstract interface implemented by concrete file conversion engines."""

    @property
    @abstractmethod
    def engine_id(self) -> str:
        raise NotImplementedError

    @property
    @abstractmethod
    def name(self) -> str:
        raise NotImplementedError

    @property
    @abstractmethod
    def supported_input_formats(self) -> frozenset[str]:
        raise NotImplementedError

    @property
    @abstractmethod
    def supported_output_formats(self) -> frozenset[str]:
        raise NotImplementedError

    def can_convert(self, input_format: str, output_format: str) -> bool:
        try:
            source = normalize_format(input_format)
            target = normalize_format(output_format)
        except ValueError:
            return False
        return (
            source in self.supported_input_formats
            and target in self.supported_output_formats
        )

    def can_convert_request(
        self,
        input_format: str,
        output_format: str,
        options: Mapping[str, Any] | None = None,
    ) -> bool:
        """Allow request-aware routing without changing the default format contract."""
        return self.can_convert(input_format, output_format)

    @abstractmethod
    def convert(self, request: ConversionRequest) -> ConversionResult:
        """Write the requested output and report its exact byte size."""
        raise NotImplementedError
