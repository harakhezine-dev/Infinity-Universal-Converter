"""Offline PDF conversion, rendering, splitting, merging and optimization.

PDF rendering is performed by PDFium via pypdfium2. Document structure
operations use pypdf. Multi-file inputs are passed only by ConversionService
after every source has been validated and copied into private snapshots.
"""
from __future__ import annotations

import json
import math
import re
import stat
import warnings
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable

from app.core.errors import ConversionError
from app.engines.base import BaseConversionEngine, ConversionRequest, ConversionResult

PDF_IMAGE_FORMATS = frozenset({"bmp", "jpg", "jpeg", "png", "tif", "tiff", "webp"})
PDF_OUTPUT_FORMATS = frozenset({"pdf", "zip"})
MAX_PDF_PAGES = 2000
MAX_PDF_ARCHIVE_PAGES = 500
MAX_RENDER_PAGE_PIXELS = 40_000_000
MAX_RENDER_TOTAL_PIXELS = 150_000_000
MAX_IMAGE_TO_PDF_TOTAL_PIXELS = 100_000_000
MAX_PDF_INPUT_FILES = 51
MAX_PDF_MERGE_PAGES = 2000
MAX_ZIP_OUTPUT_BYTES = 1024 * 1024 * 1024
DEFAULT_RENDER_DPI = 150
DEFAULT_IMAGE_DPI = 150

_PDF_HEADER = b"%PDF-"
_IMAGE_FORMATS = {
    "bmp": "BMP",
    "jpg": "JPEG",
    "jpeg": "JPEG",
    "png": "PNG",
    "tif": "TIFF",
    "tiff": "TIFF",
    "webp": "WEBP",
}
_IMAGE_FORMATS_BY_PIL = {
    "BMP": frozenset({"bmp"}),
    "JPEG": frozenset({"jpg", "jpeg"}),
    "PNG": frozenset({"png"}),
    "TIFF": frozenset({"tif", "tiff"}),
    "WEBP": frozenset({"webp"}),
}
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


class PdfConversionEngine(BaseConversionEngine):
    """Provide verified offline PDF and image-to-PDF operations."""

    def __init__(
        self,
        *,
        max_pages: int = MAX_PDF_PAGES,
        max_render_page_pixels: int = MAX_RENDER_PAGE_PIXELS,
        max_render_total_pixels: int = MAX_RENDER_TOTAL_PIXELS,
    ) -> None:
        for name, value in (
            ("max_pages", max_pages),
            ("max_render_page_pixels", max_render_page_pixels),
            ("max_render_total_pixels", max_render_total_pixels),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        self.max_pages = max_pages
        self.max_render_page_pixels = max_render_page_pixels
        self.max_render_total_pixels = max_render_total_pixels

    @property
    def engine_id(self) -> str:
        return "pypdf-pdfium"

    @property
    def name(self) -> str:
        return "PDF Tools (pypdf + PDFium)"

    @property
    def supported_input_formats(self) -> frozenset[str]:
        return frozenset({"pdf", *PDF_IMAGE_FORMATS})

    @property
    def supported_output_formats(self) -> frozenset[str]:
        return PDF_OUTPUT_FORMATS

    def can_convert_request(
        self,
        input_format: str,
        output_format: str,
        options: dict[str, Any] | None = None,
    ) -> bool:
        """Yield raster-to-PDF to OCR only for an explicit OCR operation."""
        source = input_format.strip().lower().lstrip(".")
        target = output_format.strip().lower().lstrip(".")
        if (
            source in PDF_IMAGE_FORMATS
            and target == "pdf"
            and isinstance(options, dict)
            and options.get("operation") == "ocr"
        ):
            return False
        if (
            source == "pdf"
            and target == "pdf"
            and isinstance(options, dict)
            and options.get("operation") == "ocr_pdf"
        ):
            return False
        return super().can_convert_request(source, target, options)

    @staticmethod
    def _dependencies() -> tuple[Any, Any, Any, Any, Any]:
        try:
            from PIL import Image, ImageOps, UnidentifiedImageError
            import pypdfium2 as pdfium
            from pypdf import PdfReader, PdfWriter
        except ImportError as exc:
            raise ConversionError(
                "PDF tools require pypdf, pypdfium2 and Pillow. "
                "Install the desktop dependencies."
            ) from exc
        return Image, ImageOps, UnidentifiedImageError, pdfium, (PdfReader, PdfWriter)

    @staticmethod
    def _check_cancel(request: ConversionRequest) -> None:
        if request.cancellation_check is not None:
            request.cancellation_check()

    @staticmethod
    def _check_pdf_header(path: Path) -> None:
        try:
            with path.open("rb") as stream:
                header = stream.read(1024)
        except OSError as exc:
            raise ConversionError("Cannot read the PDF input file") from exc
        if _PDF_HEADER not in header:
            raise ConversionError(
                "The input does not contain a recognizable PDF header"
            )

    @staticmethod
    def _validate_password(options: dict[str, Any]) -> str | None:
        password = options.get("password")
        if password is not None and not isinstance(password, str):
            raise ConversionError("PDF password must be text")
        if password is not None and len(password) > 1024:
            raise ConversionError("PDF password is too long")
        return password or None

    @staticmethod
    def _open_reader(path: Path, password: str | None, PdfReader: Any) -> Any:
        PdfConversionEngine._check_pdf_header(path)
        reader = None
        try:
            reader = PdfReader(
                path,
                strict=False,
                root_object_recovery_limit=10_000,
                xref_stream_maximum_entries=2_000_000,
                xref_rebuild_maximum_entries=2_000_000,
            )
            if reader.is_encrypted:
                if not password:
                    raise ConversionError(
                        "This PDF is password-protected. Enter its password to continue."
                    )
                result = reader.decrypt(password)
                if not result:
                    raise ConversionError("The PDF password is incorrect")
            page_count = len(reader.pages)
            if page_count < 1:
                raise ConversionError("The PDF does not contain any pages")
            if page_count > MAX_PDF_PAGES:
                raise ConversionError(
                    f"The PDF exceeds the {MAX_PDF_PAGES:,}-page processing limit"
                )
            return reader
        except ConversionError:
            if reader is not None:
                reader.close()
            raise
        except Exception as exc:
            if reader is not None:
                reader.close()
            raise ConversionError(
                "The PDF is damaged, encrypted, unsupported or too complex to read"
            ) from exc

    @staticmethod
    def _reader_metadata(reader: Any) -> dict[str, str]:
        metadata = reader.metadata
        if metadata is None:
            return {}
        result: dict[str, str] = {}
        for key, value in metadata.items():
            key_text = str(key)
            if key_text.startswith("/") and value is not None:
                result[key_text] = str(value)
        return result

    @staticmethod
    def _add_metadata(writer: Any, metadata: dict[str, str]) -> None:
        if metadata:
            writer.add_metadata(metadata)

    @staticmethod
    def _page_range(
        page_count: int,
        options: dict[str, Any],
        *,
        max_selected: int,
    ) -> tuple[int, ...]:
        start = options.get("page_start", 1)
        end = options.get("page_end", page_count)
        for name, value in (("page_start", start), ("page_end", end)):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ConversionError(f"{name} must be a 1-based integer page number")
        if start < 1 or end < start or end > page_count:
            raise ConversionError(
                f"Page range must be within 1..{page_count} and start <= end"
            )
        if end - start + 1 > max_selected:
            raise ConversionError(
                f"At most {max_selected} pages may be processed in one operation"
            )
        return tuple(range(start - 1, end))

    @staticmethod
    def _validate_options(
        request: ConversionRequest,
    ) -> tuple[str, dict[str, Any], str | None]:
        options = dict(request.options)
        source_format = request.input_format
        target_format = request.output_format
        password = PdfConversionEngine._validate_password(options)

        if source_format in PDF_IMAGE_FORMATS and target_format == "pdf":
            operation = options.pop("operation", "images_to_pdf")
            allowed = {"dpi", "quality", "background", "password"}
            if operation != "images_to_pdf":
                raise ConversionError("Unsupported image-to-PDF operation")
            if len(request.additional_input_paths) + 1 > MAX_PDF_INPUT_FILES:
                raise ConversionError(
                    f"At most {MAX_PDF_INPUT_FILES} images can be combined into one PDF"
                )
            return operation, PdfConversionEngine._validate_common_options(
                options, allowed, password
            ), password

        if source_format != "pdf":
            raise ConversionError(f"Unsupported PDF input format: {source_format}")

        if target_format == "zip":
            operation = options.pop("operation", "render")
            if operation == "render":
                allowed = {
                    "page_start", "page_end", "dpi", "image_format",
                    "quality", "password",
                }
            elif operation == "split":
                allowed = {"page_start", "page_end", "password"}
            else:
                raise ConversionError("ZIP output supports render or split operations")
            if request.additional_input_paths:
                raise ConversionError("PDF render/split accepts exactly one PDF input")
            return operation, PdfConversionEngine._validate_common_options(
                options, allowed, password
            ), password

        if target_format == "pdf":
            operation = options.pop("operation", "extract")
            if operation == "merge":
                allowed = {"password"}
                if len(request.additional_input_paths) < 1:
                    raise ConversionError("PDF merge requires at least two PDF files")
                if len(request.additional_input_paths) + 1 > MAX_PDF_INPUT_FILES:
                    raise ConversionError(
                        f"At most {MAX_PDF_INPUT_FILES} PDFs can be merged at once"
                    )
            elif operation == "extract":
                allowed = {"page_start", "page_end", "password"}
                if request.additional_input_paths:
                    raise ConversionError("PDF page extraction accepts one PDF input")
            elif operation == "compress":
                allowed = {"password"}
                if request.additional_input_paths:
                    raise ConversionError("PDF compression accepts one PDF input")
            else:
                raise ConversionError("Unsupported PDF operation")
            return operation, PdfConversionEngine._validate_common_options(
                options, allowed, password
            ), password

        raise ConversionError(f"Unsupported PDF output format: {target_format}")

    @staticmethod
    def _validate_common_options(
        options: dict[str, Any],
        allowed: set[str],
        password: str | None,
    ) -> dict[str, Any]:
        unknown = set(options) - allowed
        if unknown:
            raise ConversionError(
                "Unsupported PDF option(s): "
                + ", ".join(sorted(str(key) for key in unknown))
            )
        result = dict(options)
        if "dpi" in allowed:
            dpi = result.get("dpi", DEFAULT_RENDER_DPI)
            if isinstance(dpi, bool) or not isinstance(dpi, int) or not 72 <= dpi <= 300:
                raise ConversionError("DPI must be an integer between 72 and 300")
            result["dpi"] = dpi
        if "quality" in allowed:
            quality = result.get("quality", 90)
            if isinstance(quality, bool) or not isinstance(quality, int) or not 1 <= quality <= 100:
                raise ConversionError("Image quality must be an integer from 1 to 100")
            result["quality"] = quality
        if "image_format" in allowed:
            image_format = result.get("image_format", "png")
            if image_format not in {"png", "jpg", "webp"}:
                raise ConversionError("Rendered images must use PNG, JPEG or WEBP")
            result["image_format"] = image_format
        if "background" in allowed:
            background = result.get("background", "#FFFFFF")
            if not isinstance(background, str) or not _HEX_COLOR.fullmatch(background):
                raise ConversionError("Background must be a color such as #FFFFFF")
            result["background"] = background.upper()
        if "password" in allowed and password is not None:
            result["password"] = password
        return result

    @staticmethod
    def _validate_zip(path: Path, expected_entries: int) -> None:
        try:
            with zipfile.ZipFile(path, "r") as archive:
                names = archive.namelist()
                if len(names) != expected_entries or archive.testzip() is not None:
                    raise ConversionError("Generated PDF archive failed integrity verification")
        except ConversionError:
            raise
        except (OSError, zipfile.BadZipFile) as exc:
            raise ConversionError("Generated PDF archive is invalid") from exc

    @staticmethod
    def _verify_pdf(path: Path, expected_pages: int, PdfReader: Any) -> None:
        reader = None
        try:
            reader = PdfReader(path, strict=False, root_object_recovery_limit=10_000)
            if reader.is_encrypted:
                raise ConversionError("Generated PDF unexpectedly requires a password")
            if len(reader.pages) != expected_pages or expected_pages < 1:
                raise ConversionError("Generated PDF page-count verification failed")
        except ConversionError:
            raise
        except Exception as exc:
            raise ConversionError("Generated PDF failed integrity verification") from exc
        finally:
            if reader is not None:
                reader.close()

    def _render_pdf(
        self,
        request: ConversionRequest,
        output_path: Path,
        options: dict[str, Any],
        password: str | None,
        page_count: int,
        pdfium: Any,
        Image: Any,
    ) -> int:
        page_indices = self._page_range(
            page_count, options, max_selected=MAX_PDF_ARCHIVE_PAGES
        )
        dpi = options["dpi"]
        image_format = options["image_format"]
        pil_format = {"png": "PNG", "jpg": "JPEG", "webp": "WEBP"}[image_format]
        quality = options.get("quality", 90)
        total_pixels = 0
        output_bytes = 0
        expected_entries = len(page_indices) + 1

        with pdfium.PdfDocument(request.input_path, password=password) as document:
            if len(document) != page_count:
                raise ConversionError("PDF renderer and parser reported different page counts")
            with zipfile.ZipFile(
                output_path, "w", compression=zipfile.ZIP_STORED
            ) as archive:
                manifest = {
                    "source_name": request.input_path.name,
                    "operation": "pdf_to_images",
                    "dpi": dpi,
                    "image_format": image_format,
                    "page_numbers": [index + 1 for index in page_indices],
                }
                for page_index in page_indices:
                    self._check_cancel(request)
                    page = document[page_index]
                    try:
                        width_points, height_points = page.get_size()
                        if (
                            not math.isfinite(width_points)
                            or not math.isfinite(height_points)
                            or width_points <= 0
                            or height_points <= 0
                        ):
                            raise ConversionError("PDF page has invalid dimensions")
                        width_pixels = math.ceil(width_points * dpi / 72)
                        height_pixels = math.ceil(height_points * dpi / 72)
                        pixels = width_pixels * height_pixels
                        if (
                            width_pixels > 20_000
                            or height_pixels > 20_000
                            or pixels > self.max_render_page_pixels
                        ):
                            raise ConversionError(
                                f"Page {page_index + 1} exceeds the raster pixel safety limit"
                            )
                        total_pixels += pixels
                        if total_pixels > self.max_render_total_pixels:
                            raise ConversionError(
                                "Selected PDF pages exceed the total raster pixel safety limit"
                            )

                        bitmap = page.render(
                            scale=dpi / 72.0,
                            fill_color=(255, 255, 255, 255),
                            may_draw_forms=True,
                        )
                        try:
                            rendered = bitmap.to_pil()
                            try:
                                rgb = rendered.convert("RGB")
                                try:
                                    with BytesIO() as buffer:
                                        save_options = (
                                            {"quality": quality, "optimize": True}
                                            if pil_format in {"JPEG", "WEBP"}
                                            else {"optimize": True}
                                        )
                                        rgb.save(buffer, format=pil_format, **save_options)
                                        payload = buffer.getvalue()
                                finally:
                                    rgb.close()
                            finally:
                                rendered.close()
                        finally:
                            bitmap.close()

                        output_bytes += len(payload)
                        if output_bytes > MAX_ZIP_OUTPUT_BYTES:
                            raise ConversionError("Rendered images exceed the 1 GiB output safety limit")
                        file_name = f"page-{page_index + 1:04d}.{image_format}"
                        archive.writestr(file_name, payload)
                    finally:
                        page.close()
                    self._check_cancel(request)

                archive.writestr(
                    "manifest.json",
                    json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
                )
        self._validate_zip(output_path, expected_entries)
        return len(page_indices)

    def _split_pdf(
        self,
        request: ConversionRequest,
        output_path: Path,
        reader: Any,
        PdfWriter: Any,
    ) -> int:
        indices = self._page_range(
            len(reader.pages),
            dict(request.options),
            max_selected=MAX_PDF_ARCHIVE_PAGES,
        )
        metadata = self._reader_metadata(reader)
        with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_STORED) as archive:
            manifest = {
                "source_name": request.input_path.name,
                "operation": "split_pdf",
                "page_numbers": [index + 1 for index in indices],
            }
            for index in indices:
                self._check_cancel(request)
                writer = PdfWriter()
                writer.add_page(reader.pages[index])
                self._add_metadata(writer, metadata)
                with BytesIO() as buffer:
                    writer.write(buffer)
                    payload = buffer.getvalue()
                archive.writestr(f"page-{index + 1:04d}.pdf", payload)
                if sum(item.file_size for item in archive.infolist()) > MAX_ZIP_OUTPUT_BYTES:
                    raise ConversionError("Split PDF outputs exceed the 1 GiB safety limit")
            archive.writestr(
                "manifest.json",
                json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
            )
        self._validate_zip(output_path, len(indices) + 1)
        return len(indices)

    def _extract_pdf(
        self,
        request: ConversionRequest,
        output_path: Path,
        reader: Any,
        PdfWriter: Any,
    ) -> int:
        indices = self._page_range(
            len(reader.pages),
            dict(request.options),
            max_selected=self.max_pages,
        )
        writer = PdfWriter()
        writer.append(reader, pages=(indices[0], indices[-1] + 1))
        self._add_metadata(writer, self._reader_metadata(reader))
        writer.write(output_path)
        self._verify_pdf(output_path, len(indices), PdfReader=type(reader))
        return len(indices)

    def _compress_pdf(
        self,
        request: ConversionRequest,
        output_path: Path,
        reader: Any,
        PdfWriter: Any,
    ) -> int:
        page_count = len(reader.pages)
        writer = PdfWriter()
        writer.clone_document_from_reader(reader)
        for page in writer.pages:
            self._check_cancel(request)
            page.compress_content_streams()
        writer.compress_identical_objects(
            remove_duplicates=True,
            remove_unreferenced=True,
        )
        writer.write(output_path)
        self._verify_pdf(output_path, page_count, PdfReader=type(reader))
        return page_count

    def _merge_pdfs(
        self,
        request: ConversionRequest,
        output_path: Path,
        PdfReader: Any,
        PdfWriter: Any,
        password: str | None,
    ) -> int:
        source_paths = (request.input_path, *request.additional_input_paths)
        writer = PdfWriter()
        total_pages = 0
        first_metadata: dict[str, str] = {}
        readers = []
        try:
            for index, source_path in enumerate(source_paths):
                self._check_cancel(request)
                reader = self._open_reader(source_path, password, PdfReader)
                readers.append(reader)
                total_pages += len(reader.pages)
                if total_pages > MAX_PDF_MERGE_PAGES:
                    raise ConversionError(
                        f"PDF merge exceeds the {MAX_PDF_MERGE_PAGES:,}-page limit"
                    )
                if index == 0:
                    first_metadata = self._reader_metadata(reader)
                writer.append(reader)
            self._add_metadata(writer, first_metadata)
            writer.compress_identical_objects(
                remove_duplicates=True,
                remove_unreferenced=True,
            )
            self._check_cancel(request)
            writer.write(output_path)
            self._verify_pdf(output_path, total_pages, PdfReader=PdfReader)
            return total_pages
        finally:
            for reader in readers:
                reader.close()

    def _images_to_pdf(
        self,
        request: ConversionRequest,
        output_path: Path,
        options: dict[str, Any],
        Image: Any,
        ImageOps: Any,
        UnidentifiedImageError: type[Exception],
        PdfReader: Any,
    ) -> int:
        source_paths = (request.input_path, *request.additional_input_paths)
        dpi = options["dpi"]
        quality = options["quality"]
        background = options["background"]
        total_pixels = 0
        prepared_images = []
        expected_formats = _IMAGE_FORMATS_BY_PIL

        try:
            for source_path in source_paths:
                self._check_cancel(request)
                expected = _IMAGE_FORMATS.get(source_path.suffix.lower().lstrip("."))
                if expected is None:
                    raise ConversionError(
                        f"Unsupported image type for PDF input: {source_path.suffix}"
                    )
                try:
                    with warnings.catch_warnings():
                        warnings.simplefilter("error", Image.DecompressionBombWarning)
                        with Image.open(source_path, formats=tuple(expected_formats)) as probe:
                            if probe.format != expected:
                                raise ConversionError(
                                    "Image content does not match its filename extension"
                                )
                            width, height = probe.size
                            if width <= 0 or height <= 0 or width * height > 40_000_000:
                                raise ConversionError(
                                    "Image exceeds the 40,000,000-pixel safety limit"
                                )
                            if getattr(probe, "n_frames", 1) != 1:
                                raise ConversionError(
                                    "Multi-frame images must be converted to a single frame before image-to-PDF"
                                )
                            probe.verify()
                        with Image.open(source_path, formats=tuple(expected_formats)) as source:
                            source.load()
                            with ImageOps.exif_transpose(source) as oriented:
                                rgba = oriented.convert("RGBA")
                                try:
                                    canvas = Image.new("RGB", rgba.size, background)
                                    try:
                                        canvas.paste(rgba, mask=rgba.getchannel("A"))
                                    except Exception:
                                        canvas.close()
                                        raise
                                finally:
                                    rgba.close()
                except ConversionError:
                    raise
                except (Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
                    raise ConversionError("Image dimensions exceed the safe decoding limit") from exc
                except (UnidentifiedImageError, OSError, ValueError, SyntaxError, EOFError) as exc:
                    raise ConversionError("Input is not a valid supported raster image") from exc

                total_pixels += canvas.width * canvas.height
                if total_pixels > MAX_IMAGE_TO_PDF_TOTAL_PIXELS:
                    canvas.close()
                    raise ConversionError(
                        "Combined image pixels exceed the 100,000,000-pixel safety limit"
                    )
                prepared_images.append(canvas)
                self._check_cancel(request)

            if not prepared_images:
                raise ConversionError("At least one image is required")
            first, *rest = prepared_images
            first.save(
                output_path,
                format="PDF",
                save_all=True,
                append_images=rest,
                resolution=dpi,
                quality=quality,
            )
        except (ConversionError, Exception):
            raise
        finally:
            for image in prepared_images:
                image.close()

        expected_pages = len(source_paths)
        self._verify_pdf(output_path, expected_pages, PdfReader)
        return expected_pages

    def convert(self, request: ConversionRequest) -> ConversionResult:
        """Execute one PDF/image operation inside ConversionService staging."""
        self._check_cancel(request)
        Image, ImageOps, UnidentifiedImageError, pdfium, pdf_classes = self._dependencies()
        PdfReader, PdfWriter = pdf_classes
        operation, options, password = self._validate_options(request)
        output_path = request.output_path

        try:
            if request.input_format in PDF_IMAGE_FORMATS:
                page_count = self._images_to_pdf(
                    request,
                    output_path,
                    options,
                    Image,
                    ImageOps,
                    UnidentifiedImageError,
                    PdfReader,
                )
            elif operation == "merge":
                page_count = self._merge_pdfs(
                    request, output_path, PdfReader, PdfWriter, password
                )
            else:
                reader = self._open_reader(request.input_path, password, PdfReader)
                try:
                    if operation == "render":
                        page_count = self._render_pdf(
                            request,
                            output_path,
                            options,
                            password,
                            len(reader.pages),
                            pdfium,
                            Image,
                        )
                    elif operation == "split":
                        page_count = self._split_pdf(
                            request, output_path, reader, PdfWriter
                        )
                    elif operation == "extract":
                        page_count = self._extract_pdf(
                            request, output_path, reader, PdfWriter
                        )
                    elif operation == "compress":
                        page_count = self._compress_pdf(
                            request, output_path, reader, PdfWriter
                        )
                    else:
                        raise ConversionError("Unsupported PDF operation")
                finally:
                    reader.close()

            output_info = output_path.lstat()
            if not stat.S_ISREG(output_info.st_mode) or output_info.st_size <= 0:
                raise ConversionError("PDF engine produced an invalid output file")
            return ConversionResult(
                input_path=request.input_path,
                output_path=output_path,
                engine_id=self.engine_id,
                bytes_written=output_info.st_size,
            )
        except ConversionError:
            raise
        except Exception as exc:
            raise ConversionError(
                "PDF conversion failed. The document may be damaged, encrypted, unsupported or too complex."
            ) from exc
        finally:
            self._check_cancel(request)
