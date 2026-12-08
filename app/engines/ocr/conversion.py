"""Offline image OCR using the application-bundled Tesseract runtime."""
from __future__ import annotations

import logging
import os
import stat
import subprocess
import tempfile
import time
import warnings
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from typing import Any, Callable, Iterator

from app.core.errors import ConversionError, OutputExistsError
from app.engines.base import (
    BaseConversionEngine,
    ConversionRequest,
    ConversionResult,
)
from app.engines.ocr.runtime import TesseractRuntime
from app.engines.ocr.process_control import (
    attach_process_guard,
    process_creation_options,
)
from app.jobs.errors import JobCancelledError

_LOGGER = logging.getLogger("infinity_converter")


@contextmanager
def _temporary_ocr_workspace() -> Iterator[Path]:
    """Use a private OCR workspace and diagnose cleanup failures."""
    temporary = tempfile.TemporaryDirectory(prefix="iuc-ocr-")
    workspace = Path(temporary.name)
    try:
        yield workspace
    except BaseException as operation_error:
        try:
            temporary.cleanup()
        except OSError as cleanup_error:
            message = (
                "OCR temporary workspace cleanup failed at "
                f"'{workspace}': {cleanup_error}. Temporary OCR data may remain; "
                "inspect the application log and remove it after confirming OCR is no longer running."
            )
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
            _LOGGER.error(
                "OCR temporary workspace cleanup failed at '%s': %s. "
                "Temporary OCR data may remain; inspect the application log.",
                workspace,
                cleanup_error,
                exc_info=(
                    type(cleanup_error),
                    cleanup_error,
                    cleanup_error.__traceback__,
                ),
            )


SUPPORTED_OCR_INPUT_FORMATS = frozenset(
    {"bmp", "jpg", "jpeg", "png", "tif", "tiff", "webp"}
)
SUPPORTED_OCR_LANGUAGES = frozenset({"eng", "mya", "eng+mya"})
SUPPORTED_PAGE_SEGMENTATION_MODES = frozenset({1, 3, 4, 5, 6, 7, 11, 12, 13})
MAX_OCR_INPUT_BYTES = 80 * 1024 * 1024
MAX_OCR_IMAGE_PIXELS = 40_000_000
MAX_OCR_OUTPUT_BYTES = 16 * 1024 * 1024
MAX_OCR_PDF_OUTPUT_BYTES = 128 * 1024 * 1024
MAX_OCR_NORMALIZED_BYTES = 128 * 1024 * 1024
DEFAULT_OCR_TIMEOUT_SECONDS = 180


def _check_cancel(request: ConversionRequest) -> None:
    if request.cancellation_check is not None:
        request.cancellation_check()


class OCRConversionEngine(BaseConversionEngine):
    """Extract searchable text from one raster image using bundled Tesseract.

    The OCR process is started with an absolute executable path, no shell,
    private working directory, restricted environment and a hard timeout.
    No network requests or runtime downloads are performed.
    """

    def __init__(
        self,
        runtime: TesseractRuntime | None = None,
        *,
        max_input_bytes: int = MAX_OCR_INPUT_BYTES,
        max_pixels: int = MAX_OCR_IMAGE_PIXELS,
        max_output_bytes: int = MAX_OCR_OUTPUT_BYTES,
        default_timeout_seconds: int = DEFAULT_OCR_TIMEOUT_SECONDS,
        popen_factory: Callable[..., Any] | None = None,
    ) -> None:
        for name, value in (
            ("max_input_bytes", max_input_bytes),
            ("max_pixels", max_pixels),
            ("max_output_bytes", max_output_bytes),
            ("default_timeout_seconds", default_timeout_seconds),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        self.runtime = runtime
        self.max_input_bytes = max_input_bytes
        self.max_pixels = max_pixels
        self.max_output_bytes = max_output_bytes
        self.default_timeout_seconds = default_timeout_seconds
        self._popen = popen_factory or subprocess.Popen

    @property
    def engine_id(self) -> str:
        return "tesseract-bundled-ocr"

    @property
    def name(self) -> str:
        return "Offline English and Myanmar OCR (Tesseract)"

    @property
    def supported_input_formats(self) -> frozenset[str]:
        return SUPPORTED_OCR_INPUT_FORMATS

    @property
    def supported_output_formats(self) -> frozenset[str]:
        return frozenset({"txt", "pdf"})

    def can_convert(self, input_format: str, output_format: str) -> bool:
        """Default OCR pair is raster image to text, never generic image-to-PDF."""
        try:
            source = input_format.strip().lower().lstrip(".")
            target = output_format.strip().lower().lstrip(".")
        except AttributeError:
            return False
        return source in SUPPORTED_OCR_INPUT_FORMATS and target == "txt"

    def can_convert_request(
        self,
        input_format: str,
        output_format: str,
        options: dict[str, Any] | None = None,
    ) -> bool:
        """Route searchable PDF only when the caller explicitly requests OCR."""
        try:
            source = input_format.strip().lower().lstrip(".")
            target = output_format.strip().lower().lstrip(".")
        except AttributeError:
            return False
        if target == "pdf":
            return (
                source in SUPPORTED_OCR_INPUT_FORMATS
                and isinstance(options, dict)
                and options.get("operation") == "ocr"
            )
        return self.can_convert(source, target)

    def _resolve_runtime(self) -> TesseractRuntime:
        runtime = self.runtime or TesseractRuntime.resolve()
        if not runtime.executable.is_file():
            raise ConversionError("The bundled OCR executable is missing")
        if not runtime.tessdata.is_dir():
            raise ConversionError("The bundled OCR language data is missing")
        _LOGGER.info(
            "Using bundled Tesseract %s; traineddata variants: %s",
            runtime.manifest.get("version", "unknown"),
            runtime.manifest.get("model_variants", {}),
        )
        return runtime

    def _copy_private_input(
        self,
        source: Path,
        destination: Path,
        cancellation_check: Callable[[], None] | None,
    ) -> None:
        """Copy one opened regular image to a private snapshot without following links."""
        try:
            before = source.lstat()
        except OSError as exc:
            raise ConversionError("Cannot inspect the OCR input image") from exc
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        if (
            not stat.S_ISREG(before.st_mode)
            or getattr(before, "st_file_attributes", 0) & reparse_flag
        ):
            raise ConversionError("OCR input must be a regular, non-link image file")
        if before.st_size <= 0:
            raise ConversionError("OCR input must not be empty")
        if before.st_size > self.max_input_bytes:
            raise ConversionError(
                f"OCR input exceeds the configured size limit of {self.max_input_bytes} bytes"
            )

        source_flags = (
            os.O_RDONLY
            | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
        )
        source_fd: int | None = None
        destination_fd: int | None = None
        destination_identity: tuple[int, int] | None = None
        created_destination = False
        try:
            source_fd = os.open(source, source_flags)
            opened = os.fstat(source_fd)
            if (
                not stat.S_ISREG(opened.st_mode)
                or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino)
                or opened.st_size != before.st_size
                or getattr(opened, "st_mtime_ns", None) != getattr(before, "st_mtime_ns", None)
            ):
                raise ConversionError("OCR input changed while being opened")

            destination_fd = os.open(
                destination,
                os.O_WRONLY
                | os.O_CREAT
                | os.O_EXCL
                | getattr(os, "O_BINARY", 0)
                | getattr(os, "O_NOFOLLOW", 0),
                0o600,
            )
            created_destination = True
            destination_stat = os.fstat(destination_fd)
            destination_identity = (destination_stat.st_dev, destination_stat.st_ino)
            total = 0
            with os.fdopen(source_fd, "rb") as input_stream:
                source_fd = None
                with os.fdopen(destination_fd, "wb") as output_stream:
                    destination_fd = None
                    while True:
                        if cancellation_check is not None:
                            cancellation_check()
                        chunk = input_stream.read(1024 * 1024)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > self.max_input_bytes:
                            raise ConversionError("OCR input exceeds the configured size limit")
                        output_stream.write(chunk)
                    output_stream.flush()
                    os.fsync(output_stream.fileno())
                after = os.fstat(input_stream.fileno())

            if (
                total != before.st_size
                or (after.st_dev, after.st_ino) != (opened.st_dev, opened.st_ino)
                or after.st_size != opened.st_size
                or getattr(after, "st_mtime_ns", None) != getattr(opened, "st_mtime_ns", None)
            ):
                raise ConversionError("OCR input changed while being copied")
            # The temporary-directory owner now owns this verified snapshot.
            created_destination = False
        except FileExistsError:
            raise ConversionError("The private OCR input snapshot already exists")
        except ConversionError:
            raise
        except OSError as exc:
            raise ConversionError("Could not create a private OCR input snapshot") from exc
        finally:
            if source_fd is not None:
                os.close(source_fd)
            if destination_fd is not None:
                os.close(destination_fd)
            if created_destination and destination_identity is not None:
                try:
                    current = destination.lstat()
                    if (
                        stat.S_ISREG(current.st_mode)
                        and (current.st_dev, current.st_ino) == destination_identity
                        and not getattr(current, "st_file_attributes", 0) & reparse_flag
                    ):
                        destination.unlink()
                except OSError:
                    pass

    def _validate_input(self, path: Path, input_format: str) -> None:
        try:
            from PIL import Image, UnidentifiedImageError
        except ImportError as exc:
            raise ConversionError("OCR image validation requires Pillow") from exc

        expected = {
            "bmp": "BMP",
            "jpg": "JPEG",
            "jpeg": "JPEG",
            "png": "PNG",
            "tif": "TIFF",
            "tiff": "TIFF",
            "webp": "WEBP",
        }.get(input_format)
        if expected is None:
            raise ConversionError(f"Unsupported OCR input format: {input_format}")

        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(path) as image:
                    if (image.format or "").upper() != expected:
                        raise ConversionError(
                            "OCR image content does not match its file extension"
                        )
                    width, height = image.size
                    if (
                        width <= 0
                        or height <= 0
                        or width * height > self.max_pixels
                    ):
                        raise ConversionError(
                            f"OCR image exceeds the {self.max_pixels:,}-pixel safety limit"
                        )
                    if getattr(image, "n_frames", 1) != 1:
                        raise ConversionError(
                            "Animated or multi-page images must be split before OCR"
                        )
                    image.verify()
        except ConversionError:
            raise
        except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
            raise ConversionError("OCR image dimensions exceed the safe decoding limit") from exc
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError, EOFError) as exc:
            raise ConversionError("OCR input is not a valid supported image") from exc

    def _normalize_image(self, source: Path, destination: Path) -> None:
        """Normalize validated raster input to metadata-free, white-backed PNG."""
        try:
            from PIL import Image, ImageOps, UnidentifiedImageError
        except ImportError as exc:
            raise ConversionError("OCR image normalization requires Pillow") from exc

        try:
            with Image.open(source) as original:
                normalized = ImageOps.exif_transpose(original)
                if normalized.mode in {"RGBA", "LA"} or (
                    normalized.mode == "P" and "transparency" in normalized.info
                ):
                    rgba = normalized.convert("RGBA")
                    background = Image.new("RGBA", rgba.size, "white")
                    image = Image.alpha_composite(background, rgba).convert("RGB")
                    rgba.close()
                    background.close()
                else:
                    image = normalized.convert("RGB")
                try:
                    image.save(destination, format="PNG", optimize=False)
                finally:
                    image.close()
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError, EOFError) as exc:
            raise ConversionError("Could not normalize the validated OCR image") from exc

        try:
            info = destination.lstat()
        except OSError as exc:
            raise ConversionError("Normalized OCR image was not created") from exc
        if (
            not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            or info.st_size <= 0
            or info.st_size > MAX_OCR_NORMALIZED_BYTES
        ):
            raise ConversionError("Normalized OCR image exceeds its safe output limit")

    @staticmethod
    def _validate_options(options: dict[str, Any], default_timeout: int):
        allowed = {"languages", "psm", "timeout_seconds", "operation"}
        unknown = set(options) - allowed
        if unknown:
            names = ", ".join(sorted(str(item) for item in unknown))
            raise ConversionError(f"Unsupported OCR option(s): {names}")

        operation = options.get("operation")
        if operation is not None and operation != "ocr":
            raise ConversionError("OCR operation must be 'ocr'")
        languages = options.get("languages", "eng+mya")
        if languages not in SUPPORTED_OCR_LANGUAGES:
            raise ConversionError(
                "OCR languages must be eng, mya or eng+mya"
            )
        psm = options.get("psm", 11)
        if (
            isinstance(psm, bool)
            or not isinstance(psm, int)
            or psm not in SUPPORTED_PAGE_SEGMENTATION_MODES
        ):
            raise ConversionError(
                "OCR page segmentation mode must be one of 1, 3, 4, 5, 6, 7, 11, 12 or 13"
            )
        timeout = options.get("timeout_seconds", default_timeout)
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, int)
            or not 5 <= timeout <= 300
        ):
            raise ConversionError("OCR timeout_seconds must be between 5 and 300")
        return languages, psm, timeout

    @staticmethod
    def _process_environment(runtime: TesseractRuntime, workspace: Path) -> dict[str, str]:
        """Pass only Windows loader and private temp variables to the child."""
        if os.name == "nt":
            system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
            if not system_root:
                raise ConversionError("Windows system runtime environment is unavailable")
            system32 = str(Path(system_root) / "System32")
            return {
                "SystemRoot": system_root,
                "WINDIR": system_root,
                "TEMP": str(workspace),
                "TMP": str(workspace),
                "PATH": os.pathsep.join((str(runtime.root), system32)),
            }
        return {
            "HOME": str(workspace),
            "TMPDIR": str(workspace),
            "PATH": str(runtime.root),
            "LANG": "C.UTF-8",
        }

    def _run_tesseract(
        self,
        runtime: TesseractRuntime,
        input_path: Path,
        output_base: Path,
        languages: str,
        psm: int,
        workspace: Path,
        timeout_seconds: int,
        cancellation_check: Callable[[], None] | None,
        output_format: str,
    ) -> None:
        if output_format not in {"txt", "pdf"}:
            raise ConversionError(f"Unsupported OCR output format: {output_format}")
        args = [
            str(runtime.executable),
            str(input_path),
            str(output_base),
            "-l",
            languages,
            "--oem",
            "1",
            "--psm",
            str(psm),
            "--tessdata-dir",
            str(runtime.tessdata),
        ]
        # Tesseract writes UTF-8 text by default. The "pdf" config is needed
        # only for searchable PDF output; "txt" is not a valid config file.
        if output_format == "pdf":
            args.append("pdf")
        try:
            process = self._popen(
                args,
                cwd=str(workspace),
                env=self._process_environment(runtime, workspace),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                shell=False,
                close_fds=True,
                **process_creation_options(),
            )
        except OSError as exc:
            raise ConversionError("Could not start the bundled OCR process") from exc

        try:
            process_guard = attach_process_guard(process)
        except OSError as exc:
            # Fail closed: do not run OCR when the Windows process tree cannot
            # be assigned to its kill-on-close job object.
            self._stop_process(process)
            raise ConversionError(
                "Could not establish safe OCR process-tree containment"
            ) from exc

        started = time.monotonic()
        try:
            while True:
                if cancellation_check is not None:
                    try:
                        cancellation_check()
                    except BaseException:
                        self._stop_process(process, process_guard)
                        raise
                return_code = process.poll()
                if return_code is not None:
                    if return_code != 0:
                        raise ConversionError(
                            f"OCR engine failed with exit code {return_code}"
                        )
                    return
                if time.monotonic() - started > timeout_seconds:
                    self._stop_process(process, process_guard)
                    raise ConversionError(
                        f"OCR exceeded its {timeout_seconds}-second time limit"
                    )
                time.sleep(0.1)
        finally:
            if process.poll() is None:
                self._stop_process(process, process_guard)
            if process_guard is not None:
                try:
                    process_guard.close()
                except OSError:
                    _LOGGER.exception("Could not close the OCR process-tree guard")

    @staticmethod
    def _stop_process(process: Any, process_guard: Any | None = None) -> None:
        if process.poll() is not None:
            return

        if process_guard is not None:
            try:
                process_guard.terminate()
                process.wait(timeout=2)
                return
            except (OSError, subprocess.TimeoutExpired):
                try:
                    process_guard.kill()
                    process.wait(timeout=2)
                    return
                except (OSError, subprocess.TimeoutExpired):
                    _LOGGER.error("Could not terminate the complete OCR process tree")

        # Test doubles and unsupported hosts retain a direct-child fallback.
        try:
            process.terminate()
        except OSError:
            pass
        try:
            process.wait(timeout=2)
        except (subprocess.TimeoutExpired, OSError):
            try:
                process.kill()
            except OSError:
                pass
            try:
                process.wait(timeout=2)
            except (subprocess.TimeoutExpired, OSError):
                pass

    def convert(self, request: ConversionRequest) -> ConversionResult:
        input_format = request.input_format
        if not self.can_convert_request(
            input_format,
            request.output_format,
            dict(request.options),
        ):
            raise ConversionError(
                f"The OCR conversion {input_format.upper()} to "
                f"{request.output_format.upper()} is not supported"
            )
        if request.additional_input_paths:
            raise ConversionError("OCR currently accepts exactly one image per job")

        languages, psm, timeout = self._validate_options(
            dict(request.options),
            self.default_timeout_seconds,
        )
        _check_cancel(request)
        runtime = self._resolve_runtime()

        try:
            output_info = request.output_path.lstat()
        except FileNotFoundError:
            output_info = None
        except OSError as exc:
            raise ConversionError("Cannot safely inspect the OCR output path") from exc
        if output_info is not None:
            if not stat.S_ISREG(output_info.st_mode):
                raise ConversionError("OCR output path must be a regular non-link file")
            raise OutputExistsError("OCR output file already exists")

        try:
            with _temporary_ocr_workspace() as workspace:
                private_input = workspace / ("source" + request.input_path.suffix.lower())
                self._copy_private_input(
                    request.input_path,
                    private_input,
                    request.cancellation_check,
                )
                self._validate_input(private_input, input_format)
                _check_cancel(request)
                normalized_input = workspace / "normalized.png"
                self._normalize_image(private_input, normalized_input)
                _check_cancel(request)
                output_base = workspace / "recognized"
                self._run_tesseract(
                    runtime,
                    normalized_input,
                    output_base,
                    languages,
                    psm,
                    workspace,
                    timeout,
                    request.cancellation_check,
                    request.output_format,
                )
                _check_cancel(request)
                generated = output_base.with_suffix("." + request.output_format)
                try:
                    generated_info = generated.lstat()
                except OSError as exc:
                    raise ConversionError(
                        "OCR completed without producing the requested output"
                    ) from exc
                output_limit = (
                    self.max_output_bytes
                    if request.output_format == "txt"
                    else MAX_OCR_PDF_OUTPUT_BYTES
                )
                if (
                    not stat.S_ISREG(generated_info.st_mode)
                    or generated_info.st_size <= 0
                    or generated_info.st_size > output_limit
                ):
                    raise ConversionError("OCR output is invalid or exceeds its size limit")
                try:
                    payload = generated.read_bytes()
                except OSError as exc:
                    raise ConversionError("Could not read the OCR output") from exc
                if request.output_format == "txt":
                    try:
                        text = payload.decode("utf-8")
                    except UnicodeError as exc:
                        raise ConversionError("OCR output is not valid UTF-8 text") from exc
                    if "\x00" in text:
                        raise ConversionError("OCR output contains invalid NUL characters")
                else:
                    try:
                        from pypdf import PdfReader
                        reader = PdfReader(BytesIO(payload), strict=True)
                        if len(reader.pages) != 1 or not reader.pages[0].extract_text().strip():
                            raise ConversionError(
                                "OCR PDF does not contain one page with searchable text"
                            )
                    except ConversionError:
                        raise
                    except Exception as exc:
                        raise ConversionError("OCR PDF output failed integrity validation") from exc
                _check_cancel(request)

                descriptor: int | None = None
                output_identity: tuple[int, int] | None = None
                output_created = False
                try:
                    descriptor = os.open(
                        request.output_path,
                        os.O_WRONLY
                        | os.O_CREAT
                        | os.O_EXCL
                        | getattr(os, "O_BINARY", 0)
                        | getattr(os, "O_NOFOLLOW", 0),
                        0o600,
                    )
                    output_created = True
                    info = os.fstat(descriptor)
                    output_identity = (info.st_dev, info.st_ino)
                    with os.fdopen(descriptor, "wb") as stream:
                        descriptor = None
                        stream.write(payload)
                        stream.flush()
                        os.fsync(stream.fileno())
                    _check_cancel(request)
                    output_created = False
                except FileExistsError as exc:
                    raise OutputExistsError("OCR output file already exists") from exc
                except (OutputExistsError, JobCancelledError):
                    raise
                except OSError as exc:
                    raise ConversionError("Could not write the OCR text result") from exc
                finally:
                    if descriptor is not None:
                        os.close(descriptor)
                    if output_created and output_identity is not None:
                        # Remove only the file created by this invocation.
                        try:
                            current = request.output_path.lstat()
                            if (
                                stat.S_ISREG(current.st_mode)
                                and (current.st_dev, current.st_ino) == output_identity
                            ):
                                request.output_path.unlink()
                        except OSError:
                            pass

        except (ConversionError, OutputExistsError, JobCancelledError):
            raise
        except OSError as exc:
            raise ConversionError("OCR conversion could not access its temporary files") from exc

        try:
            final_info = request.output_path.lstat()
        except OSError as exc:
            raise ConversionError("OCR text output disappeared after writing") from exc
        final_output_limit = (
            self.max_output_bytes
            if request.output_format == "txt"
            else MAX_OCR_PDF_OUTPUT_BYTES
        )
        if (
            not stat.S_ISREG(final_info.st_mode)
            or final_info.st_size > final_output_limit
        ):
            raise ConversionError("OCR output failed final validation")
        return ConversionResult(
            input_path=request.input_path,
            output_path=request.output_path,
            engine_id=self.engine_id,
            bytes_written=final_info.st_size,
        )
