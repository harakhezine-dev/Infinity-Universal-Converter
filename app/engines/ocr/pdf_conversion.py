"""Bounded offline OCR for existing multi-page PDF documents."""
from __future__ import annotations

import math
import os
import stat
import tempfile
import time
from pathlib import Path
from typing import Any

from app.core.errors import ConversionError, OutputExistsError
from app.engines.base import BaseConversionEngine, ConversionRequest, ConversionResult
from app.engines.ocr.conversion import (
    OCRConversionEngine,
    SUPPORTED_OCR_LANGUAGES,
    SUPPORTED_PAGE_SEGMENTATION_MODES,
)
from app.engines.pdf.conversion import PdfConversionEngine

MAX_OCR_PDF_INPUT_BYTES = 500 * 1024 * 1024
MAX_OCR_PDF_PAGES = 100
MAX_OCR_PDF_PAGE_PIXELS = 40_000_000
MAX_OCR_PDF_TOTAL_PIXELS = 150_000_000
MAX_OCR_PDF_OUTPUT_BYTES = 512 * 1024 * 1024
MAX_OCR_PDF_TOTAL_SECONDS = 30 * 60


class PdfOCRConversionEngine(BaseConversionEngine):
    """Create a searchable PDF from bounded, locally rendered source pages.

    Each selected page is rasterized by PDFium, normalized to a metadata-light
    PNG with its requested DPI, OCRed by the bundled Tesseract runtime, then
    merged into a new PDF. Existing searchable pages may be preserved without
    re-OCR when the caller enables skip_text_pages.
    """

    def __init__(
        self,
        ocr_engine: OCRConversionEngine | None = None,
        *,
        max_pages: int = MAX_OCR_PDF_PAGES,
        max_page_pixels: int = MAX_OCR_PDF_PAGE_PIXELS,
        max_total_pixels: int = MAX_OCR_PDF_TOTAL_PIXELS,
        max_output_bytes: int = MAX_OCR_PDF_OUTPUT_BYTES,
        total_timeout_seconds: int = MAX_OCR_PDF_TOTAL_SECONDS,
    ) -> None:
        for name, value in (
            ("max_pages", max_pages),
            ("max_page_pixels", max_page_pixels),
            ("max_total_pixels", max_total_pixels),
            ("max_output_bytes", max_output_bytes),
            ("total_timeout_seconds", total_timeout_seconds),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        self.ocr_engine = ocr_engine or OCRConversionEngine()
        self.max_pages = max_pages
        self.max_page_pixels = max_page_pixels
        self.max_total_pixels = max_total_pixels
        self.max_output_bytes = max_output_bytes
        self.total_timeout_seconds = total_timeout_seconds

    @property
    def engine_id(self) -> str:
        return "tesseract-pdf-ocr"

    @property
    def name(self) -> str:
        return "Offline multi-page PDF OCR (Tesseract + PDFium)"

    @property
    def supported_input_formats(self) -> frozenset[str]:
        return frozenset({"pdf"})

    @property
    def supported_output_formats(self) -> frozenset[str]:
        return frozenset({"pdf"})

    def can_convert(self, input_format: str, output_format: str) -> bool:
        return False

    def can_convert_request(
        self,
        input_format: str,
        output_format: str,
        options: dict[str, Any] | None = None,
    ) -> bool:
        try:
            source = input_format.strip().lower().lstrip(".")
            target = output_format.strip().lower().lstrip(".")
        except AttributeError:
            return False
        return (
            source == "pdf"
            and target == "pdf"
            and isinstance(options, dict)
            and options.get("operation") == "ocr_pdf"
        )

    @staticmethod
    def _check_cancel(request: ConversionRequest) -> None:
        if request.cancellation_check is not None:
            request.cancellation_check()

    @staticmethod
    def _validate_options(options: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "operation",
            "languages",
            "psm",
            "timeout_seconds",
            "dpi",
            "page_start",
            "page_end",
            "password",
            "skip_text_pages",
        }
        unknown = set(options) - allowed
        if unknown:
            raise ConversionError(
                "Unsupported PDF OCR option(s): "
                + ", ".join(sorted(str(item) for item in unknown))
            )
        if options.get("operation") != "ocr_pdf":
            raise ConversionError("PDF OCR operation must be 'ocr_pdf'")
        languages = options.get("languages", "eng+mya")
        if languages not in SUPPORTED_OCR_LANGUAGES:
            raise ConversionError("OCR languages must be eng, mya or eng+mya")
        psm = options.get("psm", 3)
        if isinstance(psm, bool) or not isinstance(psm, int) or psm not in SUPPORTED_PAGE_SEGMENTATION_MODES:
            raise ConversionError("OCR page segmentation mode must be one of 3, 6, 7, 11, 12 or 13")
        timeout = options.get("timeout_seconds", 120)
        if isinstance(timeout, bool) or not isinstance(timeout, int) or not 5 <= timeout <= 300:
            raise ConversionError("OCR timeout_seconds must be between 5 and 300")
        dpi = options.get("dpi", 150)
        if isinstance(dpi, bool) or not isinstance(dpi, int) or not 72 <= dpi <= 300:
            raise ConversionError("PDF OCR DPI must be an integer between 72 and 300")
        password = options.get("password")
        if password is not None and (not isinstance(password, str) or len(password) > 1024):
            raise ConversionError("PDF password must be text of at most 1024 characters")
        skip_text_pages = options.get("skip_text_pages", True)
        if not isinstance(skip_text_pages, bool):
            raise ConversionError("skip_text_pages must be a boolean")
        return {
            "languages": languages,
            "psm": psm,
            "timeout_seconds": timeout,
            "dpi": dpi,
            "page_start": options.get("page_start", 1),
            "page_end": options.get("page_end"),
            "password": password or None,
            "skip_text_pages": skip_text_pages,
        }

    @staticmethod
    def _write_exclusive(source: Path, destination: Path, limit: int, request: ConversionRequest) -> int:
        descriptor: int | None = None
        created_identity: tuple[int, int] | None = None
        created = False
        total = 0
        flags = (
            os.O_WRONLY
            | os.O_CREAT
            | os.O_EXCL
            | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
        )
        try:
            descriptor = os.open(destination, flags, 0o600)
            info = os.fstat(descriptor)
            created_identity = (info.st_dev, info.st_ino)
            created = True
            with os.fdopen(descriptor, "wb") as output:
                descriptor = None
                with source.open("rb") as input_stream:
                    while True:
                        PdfOCRConversionEngine._check_cancel(request)
                        chunk = input_stream.read(1024 * 1024)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > limit:
                            raise ConversionError("Searchable PDF exceeds its output size limit")
                        output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
            created = False
            return total
        except FileExistsError as exc:
            raise OutputExistsError("The PDF OCR output already exists") from exc
        except ConversionError:
            raise
        except OSError as exc:
            raise ConversionError("Could not safely publish the searchable PDF") from exc
        finally:
            if descriptor is not None:
                os.close(descriptor)
            if created and created_identity is not None:
                try:
                    current = destination.lstat()
                    if (
                        stat.S_ISREG(current.st_mode)
                        and (current.st_dev, current.st_ino) == created_identity
                        and not getattr(current, "st_file_attributes", 0)
                        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
                    ):
                        destination.unlink()
                except OSError:
                    pass

    def convert(self, request: ConversionRequest) -> ConversionResult:
        if not self.can_convert_request(
            request.input_format,
            request.output_format,
            dict(request.options),
        ):
            raise ConversionError("PDF OCR requires a PDF input, PDF output and operation='ocr_pdf'")
        if request.additional_input_paths:
            raise ConversionError("PDF OCR accepts exactly one source document")

        options = self._validate_options(dict(request.options))
        self._check_cancel(request)

        try:
            input_info = request.input_path.lstat()
        except OSError as exc:
            raise ConversionError("Cannot inspect the PDF OCR input") from exc
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        if (
            not stat.S_ISREG(input_info.st_mode)
            or getattr(input_info, "st_file_attributes", 0) & reparse_flag
            or input_info.st_size <= 0
            or input_info.st_size > MAX_OCR_PDF_INPUT_BYTES
        ):
            raise ConversionError("PDF OCR input must be a regular PDF no larger than 500 MiB")

        try:
            output_info = request.output_path.lstat()
        except FileNotFoundError:
            output_info = None
        except OSError as exc:
            raise ConversionError("Cannot safely inspect the PDF OCR output path") from exc
        if output_info is not None:
            raise OutputExistsError("The searchable PDF output already exists")

        runtime = self.ocr_engine._resolve_runtime()
        Image, _ImageOps, _UnidentifiedImageError, pdfium, pdf_classes = (
            PdfConversionEngine._dependencies()
        )
        PdfReader, PdfWriter = pdf_classes
        password = options["password"]
        reader = PdfConversionEngine._open_reader(
            request.input_path,
            password,
            PdfReader,
        )
        try:
            page_count = len(reader.pages)
            page_start = options["page_start"]
            page_end = options["page_end"]
            for name, value in (("page_start", page_start), ("page_end", page_end)):
                if value is not None and (
                    isinstance(value, bool) or not isinstance(value, int)
                ):
                    raise ConversionError(f"{name} must be a 1-based integer page number")
            range_options = {"page_start": page_start}
            if page_end is not None:
                range_options["page_end"] = page_end
            page_indices = PdfConversionEngine._page_range(
                page_count,
                range_options,
                max_selected=self.max_pages,
            )

            started = time.monotonic()
            total_pixels = 0
            output_readers: list[Any] = []
            writer = PdfWriter()
            PdfConversionEngine._add_metadata(
                writer,
                PdfConversionEngine._reader_metadata(reader),
            )

            with tempfile.TemporaryDirectory(prefix="iuc-pdf-ocr-") as temporary:
                workspace = Path(temporary)
                try:
                    with pdfium.PdfDocument(request.input_path, password=password) as document:
                        if len(document) != page_count:
                            raise ConversionError("PDFium and pypdf reported different page counts")
                        for page_index in page_indices:
                            self._check_cancel(request)
                            source_page = reader.pages[page_index]
                            if options["skip_text_pages"]:
                                try:
                                    existing_text = source_page.extract_text() or ""
                                except Exception:
                                    existing_text = ""
                                if existing_text.strip():
                                    writer.add_page(source_page)
                                    continue

                            page = document[page_index]
                            try:
                                width_points, height_points = page.get_size()
                                if (
                                    not math.isfinite(width_points)
                                    or not math.isfinite(height_points)
                                    or width_points <= 0
                                    or height_points <= 0
                                ):
                                    raise ConversionError(
                                        f"PDF page {page_index + 1} has invalid dimensions"
                                    )
                                width_pixels = math.ceil(width_points * options["dpi"] / 72)
                                height_pixels = math.ceil(height_points * options["dpi"] / 72)
                                pixels = width_pixels * height_pixels
                                if (
                                    width_pixels > 20_000
                                    or height_pixels > 20_000
                                    or pixels > self.max_page_pixels
                                ):
                                    raise ConversionError(
                                        f"PDF page {page_index + 1} exceeds the OCR raster pixel limit"
                                    )
                                total_pixels += pixels
                                if total_pixels > self.max_total_pixels:
                                    raise ConversionError(
                                        "Selected PDF pages exceed the total OCR pixel limit"
                                    )

                                bitmap = page.render(
                                    scale=options["dpi"] / 72.0,
                                    fill_color=(255, 255, 255, 255),
                                    may_draw_forms=True,
                                )
                                try:
                                    rendered = bitmap.to_pil()
                                    try:
                                        rgb = rendered.convert("RGB")
                                        try:
                                            image_path = workspace / f"page-{page_index + 1:04d}.png"
                                            rgb.save(
                                                image_path,
                                                format="PNG",
                                                dpi=(options["dpi"], options["dpi"]),
                                                optimize=False,
                                            )
                                        finally:
                                            rgb.close()
                                    finally:
                                        rendered.close()
                                finally:
                                    bitmap.close()
                            finally:
                                page.close()

                            remaining = self.total_timeout_seconds - (time.monotonic() - started)
                            if remaining < 5:
                                raise ConversionError("PDF OCR exceeded its total processing time limit")
                            page_timeout = min(options["timeout_seconds"], max(5, int(remaining)))
                            output_base = workspace / f"recognized-{page_index + 1:04d}"
                            self.ocr_engine._run_tesseract(
                                runtime,
                                image_path,
                                output_base,
                                options["languages"],
                                options["psm"],
                                workspace,
                                page_timeout,
                                request.cancellation_check,
                                "pdf",
                            )
                            page_pdf = output_base.with_suffix(".pdf")
                            try:
                                page_pdf_info = page_pdf.lstat()
                            except OSError as exc:
                                raise ConversionError(
                                    f"OCR did not create a PDF for source page {page_index + 1}"
                                ) from exc
                            if (
                                not stat.S_ISREG(page_pdf_info.st_mode)
                                or page_pdf_info.st_size <= 0
                                or page_pdf_info.st_size > 128 * 1024 * 1024
                            ):
                                raise ConversionError(
                                    f"OCR output for page {page_index + 1} is invalid or oversized"
                                )
                            page_reader = PdfReader(
                                page_pdf,
                                strict=False,
                                root_object_recovery_limit=10_000,
                            )
                            if page_reader.is_encrypted or len(page_reader.pages) != 1:
                                page_reader.close()
                                raise ConversionError(
                                    f"OCR output for page {page_index + 1} failed PDF validation"
                                )
                            output_readers.append(page_reader)
                            writer.add_page(page_reader.pages[0])
                            self._check_cancel(request)

                    if len(writer.pages) != len(page_indices):
                        raise ConversionError("Searchable PDF page count does not match the selected range")
                    merged_pdf = workspace / "searchable.pdf"
                    writer.write(merged_pdf)
                    PdfConversionEngine._verify_pdf(
                        merged_pdf,
                        len(page_indices),
                        PdfReader,
                    )
                    try:
                        merged_info = merged_pdf.lstat()
                    except OSError as exc:
                        raise ConversionError("Searchable PDF was not created") from exc
                    if (
                        not stat.S_ISREG(merged_info.st_mode)
                        or merged_info.st_size <= 0
                        or merged_info.st_size > self.max_output_bytes
                    ):
                        raise ConversionError("Searchable PDF exceeds its output safety limit")
                    self._check_cancel(request)
                    bytes_written = self._write_exclusive(
                        merged_pdf,
                        request.output_path,
                        self.max_output_bytes,
                        request,
                    )
                    PdfConversionEngine._verify_pdf(
                        request.output_path,
                        len(page_indices),
                        PdfReader,
                    )
                    return ConversionResult(
                        request.input_path,
                        request.output_path,
                        self.engine_id,
                        bytes_written,
                    )
                finally:
                    for page_reader in output_readers:
                        try:
                            page_reader.close()
                        except Exception:
                            pass
        finally:
            reader.close()
