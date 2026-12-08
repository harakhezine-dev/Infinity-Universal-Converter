"""Filesystem input/output validation and safe input snapshots."""
from __future__ import annotations

import hashlib
import logging
import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from app.security.errors import (
    FileSizeLimitError,
    InvalidInputFileError,
    InvalidOutputPathError,
)


from app.security.windows_publication import (
    open_windows_regular_file,
    get_windows_file_identity,
)

_LOGGER = logging.getLogger("infinity_converter")

DEFAULT_MAX_INPUT_BYTES = 500 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ValidatedInput:
    """A validated input path and its observed size."""
    path: Path
    size_bytes: int
    source_path: Path | None = None

    @property
    def original_path(self) -> Path:
        return self.source_path if self.source_path is not None else self.path


@dataclass(frozen=True, slots=True)
class ValidatedOutput:
    """A destination and filesystem identity observed during validation."""
    path: Path
    parent: Path
    exists: bool
    parent_device: int = 0
    parent_inode: int = 0
    target_device: int = 0
    target_inode: int = 0
    target_size: int = 0
    target_mtime_ns: int = 0
    target_ctime_ns: int = 0
    target_sha256: str = ""
    parent_native_identity: tuple[int, int] | None = None


class PathValidator:
    """Validate paths without modifying caller files or output destinations."""

    def __init__(self, max_input_bytes: int = DEFAULT_MAX_INPUT_BYTES) -> None:
        if (
            isinstance(max_input_bytes, bool)
            or not isinstance(max_input_bytes, int)
            or max_input_bytes <= 0
        ):
            raise ValueError("max_input_bytes must be a positive integer")
        self.max_input_bytes = max_input_bytes

    @staticmethod
    def _same_identity(left: os.stat_result, right: os.stat_result) -> bool:
        """Return True only when a stable device/inode identity is available."""
        return bool(left.st_ino and right.st_ino) and (
            left.st_dev,
            left.st_ino,
        ) == (right.st_dev, right.st_ino)

    @staticmethod
    def _hash_verified_file(path: Path, expected: os.stat_result) -> str:
        """Hash a regular target through a no-follow descriptor and recheck it."""
        if os.name == "nt":
            # O_NOFOLLOW is not a dependable Windows primitive. Hash through
            # the same native no-reparse file handle used for input snapshots.
            stream_context = open_windows_regular_file(path)
            stream = stream_context
            close_stream = True
        else:
            flags = (
                os.O_RDONLY
                | getattr(os, "O_BINARY", 0)
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0)
            )
            descriptor = os.open(path, flags)
            stream = os.fdopen(descriptor, "rb")
            close_stream = True
        try:
            before = os.fstat(stream.fileno())
            if (
                not PathValidator._same_identity(expected, before)
                or not stat.S_ISREG(before.st_mode)
                or before.st_size != expected.st_size
                or getattr(before, "st_mtime_ns", None)
                != getattr(expected, "st_mtime_ns", None)
                or getattr(before, "st_ctime_ns", None)
                != getattr(expected, "st_ctime_ns", None)
            ):
                raise InvalidOutputPathError(
                    "Existing output changed before its content fingerprint was captured"
                )
            digest = hashlib.sha256()
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
            after = os.fstat(stream.fileno())
            if (
                not PathValidator._same_identity(before, after)
                or before.st_size != after.st_size
                or getattr(before, "st_mtime_ns", None)
                != getattr(after, "st_mtime_ns", None)
                or getattr(before, "st_ctime_ns", None)
                != getattr(after, "st_ctime_ns", None)
            ):
                raise InvalidOutputPathError(
                    "Existing output changed while being fingerprinted"
                )
            return digest.hexdigest()
        finally:
            if close_stream:
                stream.close()


    def _open_input(
        self, path: Path | str
    ) -> tuple[BinaryIO, Path, os.stat_result]:
        """Open a regular input and verify the opened object against its path."""
        candidate = Path(path)
        descriptor: int | None = None
        stream: BinaryIO | None = None
        try:
            try:
                candidate_info = candidate.lstat()
            except FileNotFoundError as exc:
                raise InvalidInputFileError(
                    f"Input file does not exist: {candidate}"
                ) from exc

            reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            if (
                not stat.S_ISREG(candidate_info.st_mode)
                or getattr(candidate_info, "st_file_attributes", 0) & reparse_flag
            ):
                raise InvalidInputFileError(
                    "Input must be a regular non-symlink file; special files "
                    "and reparse points are not permitted"
                )

            if os.name == "nt":
                # Windows does not provide a dependable O_NOFOLLOW equivalent.
                # Use an OPEN_REPARSE_POINT native handle and verify its file ID.
                stream = open_windows_regular_file(candidate)
            else:
                flags = (
                    os.O_RDONLY
                    | getattr(os, "O_BINARY", 0)
                    | getattr(os, "O_NOFOLLOW", 0)
                    | getattr(os, "O_NONBLOCK", 0)
                )
                descriptor = os.open(candidate, flags)
                stream = os.fdopen(descriptor, "rb")
                descriptor = None

            opened_info = os.fstat(stream.fileno())
            reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            if (
                not stat.S_ISREG(opened_info.st_mode)
                or getattr(opened_info, "st_file_attributes", 0) & reparse_flag
            ):
                raise InvalidInputFileError(
                    "Opened input is not a regular non-reparse file"
                )
            if not self._same_identity(candidate_info, opened_info):
                raise InvalidInputFileError(
                    "Input identity could not be verified or changed during open"
                )

            resolved = candidate.resolve(strict=True)
            resolved_info = resolved.stat()
            if not self._same_identity(opened_info, resolved_info):
                raise InvalidInputFileError("Input path changed during validation")

            return stream, resolved, opened_info
        except (InvalidInputFileError, FileSizeLimitError):
            if stream is not None:
                stream.close()
            if descriptor is not None:
                os.close(descriptor)
            raise
        except (OSError, RuntimeError, ValueError) as exc:
            if stream is not None:
                stream.close()
            if descriptor is not None:
                os.close(descriptor)
            raise InvalidInputFileError(
                f"Cannot safely access input file: {candidate}"
            ) from exc

    def validate_input(self, path: Path | str) -> ValidatedInput:
        """Validate that input is readable, regular, and not a link."""
        stream, resolved, opened_info = self._open_input(path)
        try:
            size = opened_info.st_size
            if size > self.max_input_bytes:
                raise FileSizeLimitError(
                    f"Input exceeds size limit: {size} bytes"
                )
            stream.read(1)
            return ValidatedInput(
                path=resolved,
                size_bytes=size,
                source_path=resolved,
            )
        finally:
            stream.close()

    def snapshot_input(
        self,
        path: Path | str,
        snapshot_directory: Path | str,
    ) -> ValidatedInput:
        """Copy an opened input into private per-job storage.

        The copy is bounded and rejected if size, modification time, or
        metadata-change time differs from the opened file's initial snapshot.
        """
        stream, resolved, opened_info = self._open_input(path)
        snapshot_path: Path | None = None
        snapshot_fd: int | None = None
        try:
            if opened_info.st_size > self.max_input_bytes:
                raise FileSizeLimitError(
                    f"Input exceeds size limit: {opened_info.st_size} bytes"
                )

            directory = Path(snapshot_directory).resolve(strict=True)
            directory_info = directory.stat()
            if not stat.S_ISDIR(directory_info.st_mode):
                raise InvalidInputFileError(
                    "Input snapshot location must be a directory"
                )

            snapshot_fd, raw_path = tempfile.mkstemp(
                prefix="input-",
                suffix=Path(path).suffix,
                dir=directory,
            )
            snapshot_path = Path(raw_path)

            copied = 0
            with os.fdopen(snapshot_fd, "wb") as destination:
                snapshot_fd = None
                while True:
                    chunk = stream.read(1024 * 1024)
                    if not chunk:
                        break
                    copied += len(chunk)
                    if copied > self.max_input_bytes:
                        raise FileSizeLimitError(
                            f"Input exceeds size limit: more than "
                            f"{self.max_input_bytes} bytes"
                        )
                    destination.write(chunk)
                destination.flush()
                os.fsync(destination.fileno())

            after_info = os.fstat(stream.fileno())
            directory_after = directory.stat()
            if not self._same_identity(directory_info, directory_after):
                raise InvalidInputFileError(
                    "Input snapshot directory changed during copying"
                )

            if (
                copied != opened_info.st_size
                or after_info.st_size != opened_info.st_size
                or getattr(after_info, "st_mtime_ns", None)
                != getattr(opened_info, "st_mtime_ns", None)
                or getattr(after_info, "st_ctime_ns", None)
                != getattr(opened_info, "st_ctime_ns", None)
            ):
                raise InvalidInputFileError(
                    "Input changed while its private snapshot was being created"
                )

            snapshot_info = snapshot_path.lstat()
            if not stat.S_ISREG(snapshot_info.st_mode):
                raise InvalidInputFileError(
                    "Private input snapshot is not a regular file"
                )

            return ValidatedInput(
                path=snapshot_path,
                size_bytes=copied,
                source_path=resolved,
            )
        except (InvalidInputFileError, FileSizeLimitError) as operation_error:
            if snapshot_path is not None:
                try:
                    snapshot_path.unlink(missing_ok=True)
                except OSError as cleanup_error:
                    message = (
                        "Could not remove a partial private input snapshot at "
                        f"'{snapshot_path}': {cleanup_error}. The containing "
                        "temporary workspace should be cleaned by its owner."
                    )
                    operation_error.add_note(message)
                    _LOGGER.error(
                        "%s",
                        message,
                        exc_info=(
                            type(cleanup_error),
                            cleanup_error,
                            cleanup_error.__traceback__,
                        ),
                    )
            raise
        except (OSError, RuntimeError, ValueError) as exc:
            if snapshot_path is not None:
                try:
                    snapshot_path.unlink(missing_ok=True)
                except OSError as cleanup_error:
                    message = (
                        "Could not remove a partial private input snapshot at "
                        f"'{snapshot_path}': {cleanup_error}. The containing "
                        "temporary workspace should be cleaned by its owner."
                    )
                    exc.add_note(message)
                    _LOGGER.error(
                        "%s",
                        message,
                        exc_info=(
                            type(cleanup_error),
                            cleanup_error,
                            cleanup_error.__traceback__,
                        ),
                    )
            raise InvalidInputFileError(
                f"Cannot create a private input snapshot for: {path}"
            ) from exc
        finally:
            stream.close()
            if snapshot_fd is not None:
                os.close(snapshot_fd)

    def validate_output(
        self,
        path: Path | str,
        *,
        input_path: Path | str | None = None,
        overwrite: bool = False,
        capture_target_digest: bool = True,
    ) -> ValidatedOutput:
        """Validate an output destination without opening its leaf file."""
        candidate = Path(path)
        if not isinstance(overwrite, bool):
            raise InvalidOutputPathError("overwrite must be a boolean")
        if not isinstance(capture_target_digest, bool):
            raise InvalidOutputPathError(
                "capture_target_digest must be a boolean"
            )

        try:
            if candidate.name in ("", ".", ".."):
                raise InvalidOutputPathError("Invalid output filename")

            parent = candidate.parent.resolve(strict=True)
            parent_info = parent.stat()
            if not stat.S_ISDIR(parent_info.st_mode):
                raise InvalidOutputPathError(
                    f"Output parent is not a directory: {parent}"
                )

            parent_native_identity: tuple[int, int] | None = None
            if os.name == "nt":
                try:
                    from app.security.windows_publication import (
                        get_windows_file_identity,
                    )
                    parent_native_identity = get_windows_file_identity(
                        parent,
                        expect_directory=True,
                    )
                except (OSError, RuntimeError, ValueError) as exc:
                    raise InvalidOutputPathError(
                        "Could not securely capture the Windows output-directory identity"
                    ) from exc

            resolved = parent / candidate.name
            try:
                target_info = resolved.lstat()
            except FileNotFoundError:
                target_info = None

            target_exists = target_info is not None
            target_sha256 = ""
            if target_info is not None:
                reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
                if (
                    stat.S_ISLNK(target_info.st_mode)
                    or getattr(target_info, "st_file_attributes", 0) & reparse_flag
                ):
                    raise InvalidOutputPathError(
                        "Output symlinks and reparse points are not permitted"
                    )
                if not stat.S_ISREG(target_info.st_mode):
                    raise InvalidOutputPathError(
                        "Existing output must be a regular file"
                    )
                if not overwrite:
                    raise InvalidOutputPathError(
                        f"Output already exists: {resolved}"
                    )
                if capture_target_digest and os.name != "nt":
                    target_sha256 = self._hash_verified_file(
                        resolved,
                        target_info,
                    )

            if not os.access(parent, os.W_OK | os.X_OK):
                raise InvalidOutputPathError(
                    f"Output directory is not writable: {parent}"
                )

            if input_path is not None:
                source = Path(input_path).resolve(strict=True)
                if source == resolved:
                    raise InvalidOutputPathError(
                        "Input and output paths must be different"
                    )
                if target_info is not None and os.path.samefile(source, resolved):
                    raise InvalidOutputPathError(
                        "Input and output must not reference the same file"
                    )

            return ValidatedOutput(
                path=resolved,
                parent=parent,
                exists=target_exists,
                parent_device=parent_info.st_dev,
                parent_inode=parent_info.st_ino,
                target_device=target_info.st_dev if target_info else 0,
                target_inode=target_info.st_ino if target_info else 0,
                target_size=target_info.st_size if target_info else 0,
                target_mtime_ns=(
                    getattr(target_info, "st_mtime_ns", 0)
                    if target_info
                    else 0
                ),
                target_ctime_ns=(
                    getattr(target_info, "st_ctime_ns", 0)
                    if target_info
                    else 0
                ),
                target_sha256=target_sha256,
                parent_native_identity=parent_native_identity,
            )
        except InvalidOutputPathError:
            raise
        except (OSError, RuntimeError, ValueError) as exc:
            raise InvalidOutputPathError(
                f"Cannot validate output path: {candidate}"
            ) from exc
