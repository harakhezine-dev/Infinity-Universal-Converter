"""Filesystem input/output validation."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from app.security.errors import (
    FileSizeLimitError,
    InvalidInputFileError,
    InvalidOutputPathError,
)


@dataclass(frozen=True, slots=True)
class ValidatedInput:
    path: Path
    size_bytes: int


@dataclass(frozen=True, slots=True)
class ValidatedOutput:
    path: Path
    parent: Path
    exists: bool


class PathValidator:
    """Validate paths without creating, deleting or modifying files."""

    def __init__(self, max_input_bytes: int = 500 * 1024 * 1024) -> None:
        if (
            isinstance(max_input_bytes, bool)
            or not isinstance(max_input_bytes, int)
            or max_input_bytes <= 0
        ):
            raise ValueError("max_input_bytes must be a positive integer")

        self.max_input_bytes = max_input_bytes

    def validate_input(self, path: Path | str) -> ValidatedInput:
        """Validate that the input is a readable regular file."""
        candidate = Path(path)

        try:
            if not candidate.exists():
                raise InvalidInputFileError(
                    f"Input file does not exist: {candidate}"
                )

            if not candidate.is_file():
                raise InvalidInputFileError(
                    f"Input is not a regular file: {candidate}"
                )

            resolved = candidate.resolve(strict=True)
            size = resolved.stat().st_size

            if size > self.max_input_bytes:
                raise FileSizeLimitError(
                    f"Input exceeds size limit: {size} bytes"
                )

            # Open without writing to verify read access.
            with resolved.open("rb") as stream:
                stream.read(1)

            return ValidatedInput(
                path=resolved,
                size_bytes=size,
            )

        except (
            InvalidInputFileError,
            FileSizeLimitError,
        ):
            raise
        except (OSError, RuntimeError) as exc:
            raise InvalidInputFileError(
                f"Cannot access input file: {candidate}"
            ) from exc

    def validate_output(
        self,
        path: Path | str,
        *,
        input_path: Path | str | None = None,
        overwrite: bool = False,
    ) -> ValidatedOutput:
        """Validate an output path without creating the output file."""
        candidate = Path(path)

        if not isinstance(overwrite, bool):
            raise InvalidOutputPathError("overwrite must be a boolean")

        try:
            parent = candidate.parent.resolve(strict=True)

            if not parent.is_dir():
                raise InvalidOutputPathError(
                    f"Output parent is not a directory: {parent}"
                )

            resolved = parent / candidate.name

            if resolved.name in ("", ".", ".."):
                raise InvalidOutputPathError(
                    "Invalid output filename"
                )

            if resolved.is_symlink():
                raise InvalidOutputPathError(
                    "Output symlinks are not permitted"
                )

            target_exists = os.path.lexists(resolved)

            if target_exists:
                target_mode = resolved.lstat().st_mode

                if stat.S_ISDIR(target_mode):
                    raise InvalidOutputPathError(
                        "Output path points to a directory"
                    )

                if not stat.S_ISREG(target_mode):
                    raise InvalidOutputPathError(
                        "Existing output must be a regular file"
                    )

                if not overwrite:
                    raise InvalidOutputPathError(
                        f"Output already exists: {resolved}"
                    )

            if not os.access(parent, os.W_OK | os.X_OK):
                raise InvalidOutputPathError(
                    f"Output directory is not writable: {parent}"
                )

            if input_path is not None:
                source = Path(input_path).resolve(strict=False)
                target = resolved.resolve(strict=False)

                if source == target:
                    raise InvalidOutputPathError(
                        "Input and output paths must be different"
                    )

                if (
                    target_exists
                    and source.exists()
                    and os.path.samefile(source, resolved)
                ):
                    raise InvalidOutputPathError(
                        "Input and output must not reference the same file"
                    )

            return ValidatedOutput(
                path=resolved,
                parent=parent,
                exists=target_exists,
            )

        except InvalidOutputPathError:
            raise
        except (OSError, RuntimeError) as exc:
            raise InvalidOutputPathError(
                f"Cannot validate output path: {candidate}"
            ) from exc
