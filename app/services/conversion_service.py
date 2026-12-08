"""Secure conversion orchestration independent from the user interface."""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
import stat
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Iterator

from app.core.errors import ConversionError, OutputExistsError
from app.engines.base import ConversionRequest, ConversionResult
from app.engines.registry import EngineRegistry
from app.security.errors import InvalidOutputPathError
from app.security.path_validator import PathValidator, ValidatedOutput
from app.security.windows_publication import (
    get_windows_file_identity,
    publish_no_replace,
)

_LOGGER = logging.getLogger("infinity_converter")


def _cleanup_warning(kind: str, path: Path, error: OSError) -> str:
    return (
        f"{kind} cleanup failed at '{path}': {error}. "
        "The temporary data may remain; inspect the application log and "
        "remove the path manually after confirming the conversion is no longer running."
    )


@contextmanager
def _temporary_input_workspace(prefix: str) -> Iterator[Path]:
    """Create a unique input snapshot workspace and never mask conversion errors."""
    temporary = tempfile.TemporaryDirectory(prefix=prefix)
    path = Path(temporary.name)
    try:
        yield path
    except BaseException as operation_error:
        try:
            temporary.cleanup()
        except OSError as cleanup_error:
            message = _cleanup_warning("Input snapshot workspace", path, cleanup_error)
            operation_error.add_note(message)
            _LOGGER.error(
                "%s",
                message,
                exc_info=(type(cleanup_error), cleanup_error, cleanup_error.__traceback__),
            )
        raise
    else:
        try:
            temporary.cleanup()
        except OSError as cleanup_error:
            message = _cleanup_warning("Input snapshot workspace", path, cleanup_error)
            _LOGGER.error(
                "%s",
                message,
                exc_info=(type(cleanup_error), cleanup_error, cleanup_error.__traceback__),
            )


class _StagingRecoveryRequired(ConversionError):
    """Indicate that recovery data must be retained after failed rollback."""


class ConversionService:
    """Run engines against private snapshots and atomically publish outputs.

    POSIX publication uses pinned directory descriptors and renameat2.
    Windows publication is deliberately no-replace: securely replacing an
    existing destination is not implemented, so that operation fails closed.
    """

    MAX_TOTAL_INPUT_BYTES = 1024 * 1024 * 1024

    def __init__(
        self,
        registry: EngineRegistry,
        path_validator: PathValidator | None = None,
    ) -> None:
        self._registry = registry
        self._path_validator = (
            path_validator if path_validator is not None else PathValidator()
        )

    @staticmethod
    def _same_identity(
        expected_device: int,
        expected_inode: int,
        actual: os.stat_result,
    ) -> bool:
        """Fail closed when the filesystem cannot provide a stable identity."""
        return bool(expected_inode and actual.st_ino) and (
            expected_device,
            expected_inode,
        ) == (actual.st_dev, actual.st_ino)

    @staticmethod
    def _remove_staging_directory(path: Path) -> None:
        """Remove one application-created staging directory."""
        shutil.rmtree(path)

    @staticmethod
    def _create_staging_directory(parent: Path) -> Path:
        try:
            staging = Path(
                tempfile.mkdtemp(prefix=".infinity-converter-", dir=parent)
            )
            info = staging.lstat()
            if not stat.S_ISDIR(info.st_mode):
                raise ConversionError(
                    "Private output staging location is unsafe"
                )
            if os.name != "nt" and not info.st_ino:
                raise ConversionError(
                    "Filesystem cannot verify the staging directory identity"
                )
            return staging
        except ConversionError:
            raise
        except OSError as exc:
            raise ConversionError(
                f"Cannot create a private output staging location in: {parent}"
            ) from exc

    def _revalidate_destination(
        self,
        initial: ValidatedOutput,
        *,
        input_path: Path,
        overwrite: bool,
    ) -> ValidatedOutput:
        current = self._path_validator.validate_output(
            initial.path,
            input_path=input_path,
            overwrite=True,
            capture_target_digest=False,
        )

        if not self._same_identity(
            initial.parent_device, initial.parent_inode, current.parent.stat()
        ):
            raise InvalidOutputPathError(
                "Output directory identity changed during conversion"
            )
        if (
            initial.parent_native_identity is not None
            and current.parent_native_identity != initial.parent_native_identity
        ):
            raise InvalidOutputPathError(
                "Native Windows output-directory identity changed during conversion"
            )

        if initial.exists:
            if not current.exists:
                raise OutputExistsError(
                    "Output target was removed while conversion was running"
                )
            if not (
                initial.target_inode
                and current.target_inode
                and (initial.target_device, initial.target_inode)
                == (current.target_device, current.target_inode)
            ):
                raise OutputExistsError(
                    "Output target identity could not be verified or changed"
                )

            content_metadata_changed = (
                initial.target_size != current.target_size
                or initial.target_mtime_ns != current.target_mtime_ns
                or initial.target_ctime_ns != current.target_ctime_ns
            )
            if content_metadata_changed:
                raise OutputExistsError(
                    "Output target content metadata changed during conversion"
                )
        elif current.exists:
            raise OutputExistsError(
                f"Output file appeared during conversion: {current.path}"
            )

        if current.exists and not overwrite:
            raise OutputExistsError(
                f"Output file already exists: {current.path}"
            )

        # Revalidation avoids hashing the target a second time. Keep the
        # original digest so publication can verify the displaced object.
        if initial.exists and os.name != "nt":
            current = replace(
                current,
                target_sha256=initial.target_sha256,
            )
        return current

    @staticmethod
    def _sha256_at(directory_fd: int, name: str, expected: os.stat_result) -> str:
        """Hash a displaced file relative to a pinned directory descriptor."""
        descriptor = os.open(
            name,
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0),
            dir_fd=directory_fd,
        )
        with os.fdopen(descriptor, "rb") as stream:
            before = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(before.st_mode)
                or not ConversionService._same_identity(
                    expected.st_dev, expected.st_ino, before
                )
            ):
                raise OSError("Displaced output identity changed during hashing")
            digest = hashlib.sha256()
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
            after = os.fstat(stream.fileno())
            if (
                not ConversionService._same_identity(
                    before.st_dev, before.st_ino, after
                )
                or before.st_size != after.st_size
                or getattr(before, "st_mtime_ns", None)
                != getattr(after, "st_mtime_ns", None)
                or getattr(before, "st_ctime_ns", None)
                != getattr(after, "st_ctime_ns", None)
            ):
                raise OSError("Displaced output changed while being hashed")
            return digest.hexdigest()

    @staticmethod
    def _renameat2(
        source: str,
        destination: str,
        *,
        src_dir_fd: int,
        dst_dir_fd: int,
        flags: int,
    ) -> None:
        """Perform a Linux atomic rename relative to pinned directories."""
        import ctypes
        import errno

        try:
            libc = ctypes.CDLL(None, use_errno=True)
            renameat2 = libc.renameat2
        except (AttributeError, OSError) as exc:
            raise OSError(
                errno.ENOSYS,
                "Atomic renameat2 publication is unavailable",
            ) from exc

        renameat2.argtypes = (
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        )
        renameat2.restype = ctypes.c_int
        result = renameat2(
            src_dir_fd,
            os.fsencode(source),
            dst_dir_fd,
            os.fsencode(destination),
            flags,
        )
        if result != 0:
            error_number = ctypes.get_errno()
            raise OSError(
                error_number,
                os.strerror(error_number),
                destination,
            )

    @staticmethod
    def _publish_output(
        staged_output: Path,
        staging_directory: Path,
        destination: ValidatedOutput,
        *,
        overwrite: bool,
    ) -> None:
        """Publish a regular staged file without following or replacing a race."""
        parent = destination.parent
        final_path = destination.path
        stage_info = staged_output.lstat()
        if not stat.S_ISREG(stage_info.st_mode):
            raise ConversionError(
                "Staged output must be a regular, non-symlink file"
            )

        if os.name == "nt":
            if destination.exists:
                raise OutputExistsError(
                    "Secure overwrite of an existing output is not supported "
                    "on Windows yet; choose a new output filename"
                )

            current_stage = staged_output.lstat()
            if (
                not stat.S_ISREG(current_stage.st_mode)
                or not ConversionService._same_identity(
                    stage_info.st_dev, stage_info.st_ino, current_stage
                )
            ):
                raise ConversionError(
                    "Staged output changed immediately before publication"
                )

            # The Windows publisher pins both the staged file and destination
            # directory with native handles. It performs a no-replace rename
            # relative to the pinned directory handle, closing the path-based
            # parent replacement race left by os.rename().
            try:
                publish_no_replace(
                    staged_output,
                    final_path,
                    expected_parent_identity=(
                        destination.parent_native_identity
                        if destination.parent_native_identity is not None
                        else get_windows_file_identity(
                            parent,
                            expect_directory=True,
                        )
                    ),
                    expected_stage_identity=get_windows_file_identity(
                        staged_output,
                        expect_directory=False,
                    ),
                )
            except FileExistsError as exc:
                raise OutputExistsError(
                    f"Output file appeared during conversion: {final_path}"
                ) from exc
            except OSError as exc:
                raise InvalidOutputPathError(
                    f"Safe Windows output publication failed: {exc}"
                ) from exc
        else:
            supports_dir_fd = getattr(os, "supports_dir_fd", set())
            required_dir_fd_functions = (os.open, os.stat, os.unlink)
            if not all(
                function in supports_dir_fd
                for function in required_dir_fd_functions
            ):
                raise ConversionError(
                    "Safe atomic publication requires POSIX directory-descriptor support"
                )
            if not stage_info.st_dev or not stage_info.st_ino:
                raise ConversionError(
                    "Filesystem cannot verify the staged output identity"
                )

            parent_fd = os.open(
                parent,
                os.O_RDONLY
                | getattr(os, "O_DIRECTORY", 0)
                | getattr(os, "O_NOFOLLOW", 0),
            )
            staging_fd: int | None = None
            try:
                staging_fd = os.open(
                    staging_directory,
                    os.O_RDONLY
                    | getattr(os, "O_DIRECTORY", 0)
                    | getattr(os, "O_NOFOLLOW", 0),
                )
                pinned_stage_directory = os.fstat(staging_fd)
                stage_directory_path_info = staging_directory.lstat()
                if (
                    not stat.S_ISDIR(pinned_stage_directory.st_mode)
                    or not stat.S_ISDIR(stage_directory_path_info.st_mode)
                    or not ConversionService._same_identity(
                        pinned_stage_directory.st_dev,
                        pinned_stage_directory.st_ino,
                        stage_directory_path_info,
                    )
                ):
                    raise ConversionError(
                        "Private output staging directory changed"
                    )

                pinned_stage_file = os.stat(
                    staged_output.name,
                    dir_fd=staging_fd,
                    follow_symlinks=False,
                )
                if (
                    not stat.S_ISREG(pinned_stage_file.st_mode)
                    or not ConversionService._same_identity(
                        stage_info.st_dev,
                        stage_info.st_ino,
                        pinned_stage_file,
                    )
                ):
                    raise ConversionError(
                        "Staged output changed before publication"
                    )
                stage_info = pinned_stage_file

                pinned_parent = os.fstat(parent_fd)
                if not ConversionService._same_identity(
                    destination.parent_device,
                    destination.parent_inode,
                    pinned_parent,
                ):
                    raise InvalidOutputPathError(
                        "Output directory changed before publication"
                    )

                if destination.exists:
                    if not overwrite:
                        raise OutputExistsError(
                            f"Output file already exists: {final_path}"
                        )
                    if (
                        not destination.target_inode
                        or not destination.target_device
                        or not destination.target_sha256
                    ):
                        raise OutputExistsError(
                            "Cannot safely verify the existing output identity and content"
                        )

                    ConversionService._renameat2(
                        staged_output.name,
                        final_path.name,
                        src_dir_fd=staging_fd,
                        dst_dir_fd=parent_fd,
                        flags=2,  # RENAME_EXCHANGE
                    )
                    try:
                        displaced = os.stat(
                            staged_output.name,
                            dir_fd=staging_fd,
                            follow_symlinks=False,
                        )
                        unchanged = (
                            stat.S_ISREG(displaced.st_mode)
                            and (displaced.st_dev, displaced.st_ino)
                            == (
                                destination.target_device,
                                destination.target_inode,
                            )
                            and displaced.st_size == destination.target_size
                            and displaced.st_mtime_ns
                            == destination.target_mtime_ns
                            and ConversionService._sha256_at(
                                staging_fd,
                                staged_output.name,
                                displaced,
                            ) == destination.target_sha256
                        )
                    except OSError:
                        unchanged = False

                    if not unchanged:
                        try:
                            ConversionService._renameat2(
                                staged_output.name,
                                final_path.name,
                                src_dir_fd=staging_fd,
                                dst_dir_fd=parent_fd,
                                flags=2,
                            )
                        except OSError as rollback_error:
                            raise _StagingRecoveryRequired(
                                "Output target changed and atomic rollback failed; "
                                f"recovery data remains in {staging_directory}"
                            ) from rollback_error
                        raise OutputExistsError(
                            "Output target changed immediately before publication"
                        )
                else:
                    ConversionService._renameat2(
                        staged_output.name,
                        final_path.name,
                        src_dir_fd=staging_fd,
                        dst_dir_fd=parent_fd,
                        flags=1,  # RENAME_NOREPLACE
                    )

                committed = os.stat(
                    final_path.name,
                    dir_fd=parent_fd,
                    follow_symlinks=False,
                )
                if not stat.S_ISREG(committed.st_mode):
                    raise ConversionError(
                        "Published output is not a regular file"
                    )
                if not ConversionService._same_identity(
                    stage_info.st_dev, stage_info.st_ino, committed
                ):
                    raise ConversionError(
                        "Published output identity does not match the verified stage"
                    )
            finally:
                if staging_fd is not None:
                    os.close(staging_fd)
                os.close(parent_fd)

        try:
            published = final_path.lstat()
        except OSError as exc:
            raise ConversionError(
                "Output disappeared immediately after publication"
            ) from exc
        if not stat.S_ISREG(published.st_mode):
            raise ConversionError(
                "Published output is not a regular file"
            )
        if published.st_size != stage_info.st_size:
            raise ConversionError(
                "Published output size changed during publication"
            )
        if stage_info.st_ino and published.st_ino and (
            stage_info.st_dev,
            stage_info.st_ino,
        ) != (published.st_dev, published.st_ino):
            raise ConversionError(
                "Published output identity changed during publication"
            )

    @staticmethod
    def _reject_duplicate_input_files(inputs) -> None:
        """Reject hard-link aliases as well as duplicate path spellings."""
        for index, current in enumerate(inputs):
            for previous in inputs[:index]:
                try:
                    duplicate = os.path.samefile(
                        previous.original_path,
                        current.original_path,
                    )
                except OSError as exc:
                    raise ConversionError(
                        "Could not verify that conversion input files are distinct"
                    ) from exc
                if duplicate:
                    raise ConversionError(
                        "The same underlying file was supplied more than once"
                    )

    @staticmethod
    def _reject_output_aliases_inputs(
        output_path: Path,
        inputs,
    ) -> None:
        """Prevent a destination from replacing any primary or secondary input."""
        for item in inputs:
            try:
                aliases = os.path.samefile(output_path, item.original_path)
            except FileNotFoundError:
                aliases = False
            except OSError as exc:
                raise InvalidOutputPathError(
                    "Could not verify output against all input files"
                ) from exc
            if aliases:
                raise InvalidOutputPathError(
                    "Output must not reference any of the input files"
                )

    def convert(self, request: ConversionRequest) -> ConversionResult:
        if request.cancellation_check is not None:
            request.cancellation_check()
        engine = self._registry.find(
            request.input_format,
            request.output_format,
            options=request.options,
        )

        source_paths = (request.input_path, *request.additional_input_paths)
        with _temporary_input_workspace(
            prefix="infinity-converter-input-"
        ) as raw_workspace:
            validated_inputs = []
            total_input_bytes = 0
            for source_path in source_paths:
                validated = self._path_validator.snapshot_input(
                    source_path,
                    raw_workspace,
                )
                validated_inputs.append(validated)
                total_input_bytes += validated.size_bytes
                if total_input_bytes > self.MAX_TOTAL_INPUT_BYTES:
                    raise ConversionError(
                        "Combined conversion inputs exceed the 1 GiB safety limit"
                    )
                if request.cancellation_check is not None:
                    request.cancellation_check()

            self._reject_duplicate_input_files(validated_inputs)
            validated_input = validated_inputs[0]

            try:
                request.output_path.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )
            except OSError as exc:
                raise ConversionError(
                    f"Cannot prepare output directory: {request.output_path.parent}"
                ) from exc

            validated_output = self._path_validator.validate_output(
                request.output_path,
                input_path=validated_input.original_path,
                overwrite=True,
            )
            self._reject_output_aliases_inputs(
                validated_output.path,
                validated_inputs,
            )

            if validated_output.exists and not request.overwrite:
                raise OutputExistsError(
                    f"Output file already exists: {validated_output.path}"
                )

            if validated_output.exists and request.overwrite and os.name == "nt":
                raise OutputExistsError(
                    "Secure overwrite of an existing output is not supported "
                    "on Windows yet; choose a new output filename"
                )

            staging_directory = self._create_staging_directory(
                validated_output.parent
            )
            staged_output = (
                staging_directory
                / f"output{validated_output.path.suffix}"
            )
            preserve_staging = False
            try:
                safe_request = ConversionRequest(
                    input_path=validated_input.path,
                    output_path=staged_output,
                    overwrite=False,
                    options=request.options,
                    cancellation_check=request.cancellation_check,
                    additional_input_paths=tuple(
                        item.path for item in validated_inputs[1:]
                    ),
                )
                try:
                    if engine.engine_id in {
                        "pillow-raster",
                        "pypdf-pdfium",
                        "tesseract-bundled-ocr",
                        "tesseract-pdf-ocr",
                        "python-ooxml-extract",
                        "python-text",
                    }:
                        from app.workers.native_engine import run_engine_isolated

                        result = run_engine_isolated(
                            engine.engine_id,
                            safe_request,
                            cancellation_check=request.cancellation_check,
                        )
                    else:
                        # Preserve the established plugin contract. Only the
                        # built-in native engines above are covered by this gate.
                        result = engine.convert(safe_request)
                    if request.cancellation_check is not None:
                        request.cancellation_check()
                except ConversionError:
                    raise
                except Exception as exc:
                    raise ConversionError(
                        f"Conversion failed using engine: {engine.engine_id}"
                    ) from exc

                if not isinstance(result, ConversionResult):
                    raise ConversionError(
                        "Engine returned an invalid conversion result"
                    )
                if result.engine_id != engine.engine_id:
                    raise ConversionError(
                        "Engine returned a result with an unexpected engine ID"
                    )
                if (
                    result.input_path.resolve(strict=False)
                    != validated_input.path.resolve(strict=False)
                ):
                    raise ConversionError(
                        "Engine returned a result for a different input file"
                    )
                if (
                    result.output_path.resolve(strict=False)
                    != staged_output.resolve(strict=False)
                ):
                    raise ConversionError(
                        "Engine wrote to an unexpected output path"
                    )

                try:
                    staged_info = staged_output.lstat()
                except OSError as exc:
                    raise ConversionError(
                        "Engine reported success but staged output is missing"
                    ) from exc

                if not stat.S_ISREG(staged_info.st_mode):
                    raise ConversionError(
                        "Engine output must be a regular, non-symlink file"
                    )
                if result.bytes_written != staged_info.st_size:
                    raise ConversionError(
                        "Engine output size does not match its reported byte count"
                    )

                self._reject_output_aliases_inputs(
                    staged_output,
                    validated_inputs,
                )

                current_destination = self._revalidate_destination(
                    validated_output,
                    input_path=validated_input.original_path,
                    overwrite=request.overwrite,
                )
                self._reject_output_aliases_inputs(
                    current_destination.path,
                    validated_inputs,
                )
                try:
                    if request.cancellation_check is not None:
                        request.cancellation_check()
                    # Atomically make cancellation non-effective before the
                    # irreversible no-replace publication step. This closes
                    # the race where a late cancel marks a committed output
                    # as CANCELLED before the worker records completion.
                    if request.commit_start is not None:
                        request.commit_start()
                    self._publish_output(
                        staged_output,
                        staging_directory,
                        current_destination,
                        overwrite=request.overwrite,
                    )
                except _StagingRecoveryRequired:
                    preserve_staging = True
                    raise
                except FileExistsError as exc:
                    raise OutputExistsError(
                        "Output file was created by another process: "
                        f"{validated_output.path}"
                    ) from exc
                except (InvalidOutputPathError, OutputExistsError):
                    raise
                except OSError as exc:
                    raise ConversionError(
                        f"Cannot safely publish converted output: "
                        f"{validated_output.path}"
                    ) from exc

                final_info = validated_output.path.lstat()
                if not stat.S_ISREG(final_info.st_mode):
                    raise ConversionError(
                        "Published output is not a regular file"
                    )

                return ConversionResult(
                    input_path=validated_input.original_path,
                    output_path=validated_output.path,
                    engine_id=engine.engine_id,
                    bytes_written=final_info.st_size,
                )
            finally:
                if not preserve_staging:
                    # Capture the operation exception before entering the
                    # cleanup handler so a cleanup failure cannot mask it.
                    operation_error = sys.exception()
                    try:
                        self._remove_staging_directory(staging_directory)
                    except FileNotFoundError:
                        pass
                    except OSError as cleanup_error:
                        message = _cleanup_warning(
                            "Output staging directory",
                            staging_directory,
                            cleanup_error,
                        )
                        if operation_error is not None:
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
