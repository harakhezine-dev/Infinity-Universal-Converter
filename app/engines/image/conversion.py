"""Offline raster image conversion powered by Pillow.

The engine accepts only declared raster formats, verifies the decoded image
format against the source extension, and applies a conservative pixel limit.
Multi-frame inputs require an explicit frame_index so frames are never silently
discarded. EXIF/XMP and other document metadata are not copied to output files.
"""
from __future__ import annotations

import re
import stat
import warnings
from pathlib import Path
from typing import Any

from app.core.errors import ConversionError, OutputExistsError
from app.engines.base import BaseConversionEngine, ConversionRequest, ConversionResult

SUPPORTED_IMAGE_INPUT_FORMATS = frozenset(
    {"bmp", "jpg", "jpeg", "png", "tif", "tiff", "webp"}
)
SUPPORTED_IMAGE_OUTPUT_FORMATS = SUPPORTED_IMAGE_INPUT_FORMATS
DEFAULT_MAX_IMAGE_PIXELS = 40_000_000
DEFAULT_JPEG_QUALITY = 90

_EXTENSION_TO_PIL_FORMAT = {
    "bmp": "BMP",
    "jpg": "JPEG",
    "jpeg": "JPEG",
    "png": "PNG",
    "tif": "TIFF",
    "tiff": "TIFF",
    "webp": "WEBP",
}
_PIL_TO_EXTENSIONS = {
    "BMP": frozenset({"bmp"}),
    "JPEG": frozenset({"jpg", "jpeg"}),
    "PNG": frozenset({"png"}),
    "TIFF": frozenset({"tif", "tiff"}),
    "WEBP": frozenset({"webp"}),
}
_BACKGROUND_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")


class ImageConversionEngine(BaseConversionEngine):
    """Convert supported raster image formats without network access."""

    def __init__(self, *, max_pixels: int = DEFAULT_MAX_IMAGE_PIXELS) -> None:
        if (
            isinstance(max_pixels, bool)
            or not isinstance(max_pixels, int)
            or max_pixels <= 0
        ):
            raise ValueError("max_pixels must be a positive integer")
        self.max_pixels = max_pixels

    @property
    def engine_id(self) -> str:
        return "pillow-raster"

    @property
    def name(self) -> str:
        return "Raster Image Converter (Pillow)"

    @property
    def supported_input_formats(self) -> frozenset[str]:
        return SUPPORTED_IMAGE_INPUT_FORMATS

    @property
    def supported_output_formats(self) -> frozenset[str]:
        return SUPPORTED_IMAGE_OUTPUT_FORMATS

    @staticmethod
    def _pillow() -> tuple[Any, Any, type[Exception]]:
        try:
            from PIL import Image, ImageOps, UnidentifiedImageError
        except ImportError as exc:
            raise ConversionError(
                "Image conversion requires Pillow. Install the desktop dependencies."
            ) from exc
        return Image, ImageOps, UnidentifiedImageError

    @staticmethod
    def _validate_options(
        options: dict[str, Any], output_format: str
    ) -> tuple[int | None, int, tuple[int, int, int], bool]:
        allowed = {"frame_index"}
        if output_format in {"jpg", "jpeg", "webp"}:
            allowed.add("quality")
        if output_format in {"jpg", "jpeg", "bmp"}:
            allowed.add("background")
        if output_format == "webp":
            allowed.add("lossless")

        unknown = set(options) - allowed
        if unknown:
            names = ", ".join(sorted(str(item) for item in unknown))
            raise ConversionError(f"Unsupported image conversion option(s): {names}")

        frame_index = options.get("frame_index")
        if frame_index is not None and (
            isinstance(frame_index, bool)
            or not isinstance(frame_index, int)
            or frame_index < 0
        ):
            raise ConversionError("frame_index must be a non-negative integer")

        quality = options.get("quality", DEFAULT_JPEG_QUALITY)
        if (
            isinstance(quality, bool)
            or not isinstance(quality, int)
            or not 1 <= quality <= 100
        ):
            raise ConversionError("quality must be an integer from 1 to 100")

        background = options.get("background", "#FFFFFF")
        if (
            not isinstance(background, str)
            or not _BACKGROUND_PATTERN.fullmatch(background)
        ):
            raise ConversionError(
                "background must be a six-digit hex color such as #FFFFFF"
            )
        background_rgb = tuple(
            int(background[index:index + 2], 16) for index in (1, 3, 5)
        )

        lossless = options.get("lossless", False)
        if not isinstance(lossless, bool):
            raise ConversionError("lossless must be a boolean")

        return frame_index, quality, background_rgb, lossless

    def _open_verified_image(
        self,
        path: Path,
        input_format: str,
        Image: Any,
        UnidentifiedImageError: type[Exception],
    ) -> None:
        """Verify decoder format and dimensions before loading pixel data."""
        expected_format = _EXTENSION_TO_PIL_FORMAT.get(input_format)
        if expected_format is None:
            raise ConversionError(
                f"Unsupported image input format: {input_format}"
            )

        try:
            with warnings.catch_warnings():
                warnings.simplefilter(
                    "error", Image.DecompressionBombWarning
                )
                with Image.open(
                    path, formats=tuple(_PIL_TO_EXTENSIONS)
                ) as probe:
                    actual_format = (probe.format or "").upper()
                    if actual_format != expected_format:
                        raise ConversionError(
                            "Image content does not match the input file extension"
                        )
                    width, height = probe.size
                    if (
                        width <= 0
                        or height <= 0
                        or width * height > self.max_pixels
                    ):
                        raise ConversionError(
                            f"Image exceeds the {self.max_pixels:,}-pixel safety limit"
                        )
                    # Verify container/plugin integrity before the decoding pass.
                    probe.verify()
        except ConversionError:
            raise
        except Image.DecompressionBombError as exc:
            raise ConversionError(
                "Image dimensions exceed the safe decoding limit"
            ) from exc
        except Image.DecompressionBombWarning as exc:
            raise ConversionError(
                "Image dimensions exceed the safe decoding limit"
            ) from exc
        except (
            UnidentifiedImageError,
            OSError,
            ValueError,
            SyntaxError,
            EOFError,
        ) as exc:
            raise ConversionError(
                "Input is not a valid supported image file"
            ) from exc

    @staticmethod
    def _prepare_image(
        image: Any,
        target_format: str,
        background: tuple[int, int, int],
        Image: Any,
    ) -> Any:
        """Normalize target modes and flatten transparency where required."""
        if target_format in {"JPEG", "BMP"}:
            rgba = image.convert("RGBA")
            canvas = None
            try:
                canvas = Image.new("RGB", rgba.size, background)
                canvas.paste(rgba, mask=rgba.getchannel("A"))
                return canvas
            except Exception:
                if canvas is not None:
                    canvas.close()
                raise
            finally:
                rgba.close()

        if target_format == "WEBP":
            target_mode = "RGBA" if "A" in image.getbands() else "RGB"
            return image.convert(target_mode)

        # PNG/TIFF can retain grayscale and alpha. Expand palette images so
        # palette transparency is represented in the saved pixel data.
        if image.mode == "P":
            target_mode = (
                "RGBA" if "transparency" in image.info else "RGB"
            )
            return image.convert(target_mode)
        if image.mode in {
            "1", "L", "LA", "RGB", "RGBA", "I", "I;16", "F", "CMYK"
        }:
            return image.copy()
        target_mode = "RGBA" if "A" in image.getbands() else "RGB"
        return image.convert(target_mode)

    @staticmethod
    def _save_options(
        target_format: str,
        quality: int,
        lossless: bool,
    ) -> dict[str, Any]:
        if target_format == "JPEG":
            return {
                "quality": quality,
                "optimize": True,
                "progressive": True,
                "subsampling": 0,
            }
        if target_format == "PNG":
            return {"optimize": True, "compress_level": 6}
        if target_format == "WEBP":
            return {
                "quality": quality,
                "method": 4,
                "lossless": lossless,
            }
        if target_format == "TIFF":
            return {"compression": "tiff_deflate"}
        return {}

    @staticmethod
    def _remove_partial_output(path: Path, existed_before: bool) -> None:
        if existed_before:
            return
        try:
            path.unlink(missing_ok=True)
        except OSError:
            # The conversion error remains primary; the service's private
            # staging-directory cleanup is the final containment boundary.
            pass

    def convert(self, request: ConversionRequest) -> ConversionResult:
        """Decode, orient, and encode one verified raster image."""
        Image, ImageOps, UnidentifiedImageError = self._pillow()
        input_format = request.input_format
        output_format = request.output_format
        target_format = _EXTENSION_TO_PIL_FORMAT.get(output_format)

        if input_format not in SUPPORTED_IMAGE_INPUT_FORMATS:
            raise ConversionError(
                f"Unsupported image input format: {input_format}"
            )
        if target_format is None:
            raise ConversionError(
                f"Unsupported image output format: {output_format}"
            )

        frame_index, quality, background, lossless = self._validate_options(
            dict(request.options), output_format
        )

        try:
            existing_output = request.output_path.lstat()
        except FileNotFoundError:
            existing_output = None
        except OSError as exc:
            raise ConversionError("Cannot safely inspect the output path") from exc

        initial_output_exists = existing_output is not None
        if existing_output is not None:
            if not stat.S_ISREG(existing_output.st_mode):
                raise ConversionError(
                    "Image output path must be a regular non-symlink file"
                )
            raise OutputExistsError(
                "Image engines write only to new staging files; existing outputs "
                "must be handled by ConversionService publication"
            )

        try:
            if request.cancellation_check is not None:
                request.cancellation_check()
            self._open_verified_image(
                request.input_path,
                input_format,
                Image,
                UnidentifiedImageError,
            )
            if request.cancellation_check is not None:
                request.cancellation_check()

            with warnings.catch_warnings():
                warnings.simplefilter(
                    "error", Image.DecompressionBombWarning
                )
                with Image.open(
                    request.input_path,
                    formats=tuple(_PIL_TO_EXTENSIONS),
                ) as source:
                    frame_count = getattr(source, "n_frames", 1)
                    if frame_count > 1 and frame_index is None:
                        raise ConversionError(
                            "This image contains multiple frames/pages. "
                            "Choose one with the frame_index option."
                        )

                    selected_frame = 0 if frame_index is None else frame_index
                    if selected_frame >= frame_count:
                        raise ConversionError(
                            f"frame_index must be between 0 and {frame_count - 1}"
                        )

                    source.seek(selected_frame)
                    width, height = source.size
                    if width * height > self.max_pixels:
                        raise ConversionError(
                            f"Image exceeds the {self.max_pixels:,}-pixel safety limit"
                        )

                    source.load()
                    if request.cancellation_check is not None:
                        request.cancellation_check()
                    with ImageOps.exif_transpose(source) as oriented:
                        prepared = self._prepare_image(
                            oriented, target_format, background, Image
                        )
                        try:
                            save_options = self._save_options(
                                target_format, quality, lossless
                            )
                            # EXIF/XMP and unrelated document metadata are
                            # intentionally not passed to the output encoder.
                            prepared.save(
                                request.output_path,
                                format=target_format,
                                **save_options,
                            )
                            if request.cancellation_check is not None:
                                request.cancellation_check()
                        finally:
                            prepared.close()

            with Image.open(request.output_path) as output_check:
                if output_check.format != target_format:
                    raise ConversionError(
                        "Encoded image format verification failed"
                    )
                output_check.verify()

            output_size = request.output_path.stat().st_size
            if output_size <= 0:
                raise ConversionError(
                    "Image encoder produced an empty output file"
                )

            return ConversionResult(
                input_path=request.input_path,
                output_path=request.output_path,
                engine_id=self.engine_id,
                bytes_written=output_size,
            )
        except (ConversionError, OutputExistsError):
            self._remove_partial_output(
                request.output_path, initial_output_exists
            )
            raise
        except Image.DecompressionBombError as exc:
            self._remove_partial_output(
                request.output_path, initial_output_exists
            )
            raise ConversionError(
                "Image dimensions exceed the safe decoding limit"
            ) from exc
        except Image.DecompressionBombWarning as exc:
            self._remove_partial_output(
                request.output_path, initial_output_exists
            )
            raise ConversionError(
                "Image dimensions exceed the safe decoding limit"
            ) from exc
        except (
            UnidentifiedImageError,
            OSError,
            ValueError,
            SyntaxError,
            EOFError,
        ) as exc:
            self._remove_partial_output(
                request.output_path, initial_output_exists
            )
            raise ConversionError(
                "Image conversion failed; the input or output may be invalid"
            ) from exc
        except Exception:
            self._remove_partial_output(
                request.output_path, initial_output_exists
            )
            raise
