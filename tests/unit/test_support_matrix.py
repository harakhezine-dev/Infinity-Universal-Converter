"""Keep the published 3.0.0 scope matrix synchronized with implementation limits."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.core.limits import MAX_BATCH_FILES
from app.core.settings import MAX_SETTINGS_BYTES
from app.security.path_validator import DEFAULT_MAX_INPUT_BYTES
from app.engines.image.conversion import DEFAULT_MAX_IMAGE_PIXELS
from app.engines.ocr.conversion import (
    DEFAULT_OCR_TIMEOUT_SECONDS,
    MAX_OCR_IMAGE_PIXELS,
    MAX_OCR_INPUT_BYTES,
    MAX_OCR_OUTPUT_BYTES,
)
from app.engines.ocr.pdf_conversion import (
    MAX_OCR_PDF_INPUT_BYTES,
    MAX_OCR_PDF_OUTPUT_BYTES,
    MAX_OCR_PDF_PAGES,
    MAX_OCR_PDF_TOTAL_PIXELS,
    MAX_OCR_PDF_TOTAL_SECONDS,
)
from app.engines.office.conversion import (
    MAX_COMPRESSION_RATIO,
    MAX_INPUT_BYTES as MAX_OFFICE_INPUT_BYTES,
    MAX_MEMBER_BYTES,
    MAX_OUTPUT_BYTES as MAX_OFFICE_OUTPUT_BYTES,
    MAX_TOTAL_UNCOMPRESSED_BYTES,
    MAX_WORKBOOK_CELLS,
    MAX_WORKSHEET_CELLS,
    MAX_WORKSHEET_COLUMNS,
    MAX_WORKSHEET_ROWS,
    MAX_XML_BYTES,
    MAX_ZIP_ENTRIES,
)
from app.engines.pdf.conversion import (
    MAX_IMAGE_TO_PDF_TOTAL_PIXELS,
    MAX_PDF_ARCHIVE_PAGES,
    MAX_PDF_INPUT_FILES,
    MAX_PDF_MERGE_PAGES,
    MAX_PDF_PAGES,
    MAX_RENDER_PAGE_PIXELS,
    MAX_RENDER_TOTAL_PIXELS,
    MAX_ZIP_OUTPUT_BYTES,
)
from app.engines.text.conversion import (
    MAX_CSV_COLUMNS,
    MAX_CSV_FIELD_CHARS,
    MAX_CSV_ROWS,
    MAX_OUTPUT_BYTES as MAX_TEXT_OUTPUT_BYTES,
    MAX_TEXT_BYTES,
)
from app.jobs.sqlite_repository import _DEFAULT_MAX_HISTORY_ENTRIES
from app.services.conversion_service import ConversionService

ROOT = Path(__file__).resolve().parents[2]
MATRIX = (ROOT / "docs" / "support-matrix.md").read_text(encoding="utf-8")
MATRIX_NORMALIZED = " ".join(MATRIX.split())
MIB = 1024 * 1024


@pytest.mark.parametrize(
    "fragment",
    [
        f"maximum {DEFAULT_MAX_IMAGE_PIXELS:,} pixels per image",
        f"maximum {MAX_PDF_ARCHIVE_PAGES} selected pages",
        f"{MAX_PDF_PAGES:,} pages",
        f"{MAX_RENDER_PAGE_PIXELS:,} pixels/page",
        f"{MAX_RENDER_TOTAL_PIXELS:,} total render pixels",
        f"{MAX_ZIP_OUTPUT_BYTES // (1024 ** 3)} GiB image-payload ceiling",
        f"{MAX_IMAGE_TO_PDF_TOTAL_PIXELS:,} combined pixels",
        f"{MAX_PDF_INPUT_FILES} input files",
        f"{MAX_PDF_MERGE_PAGES:,} merged pages",
        f"{MAX_OCR_INPUT_BYTES // MIB} MiB input",
        f"{MAX_OCR_IMAGE_PIXELS:,} pixels",
        f"{MAX_OCR_OUTPUT_BYTES // MIB} MiB text output",
        f"default process timeout {DEFAULT_OCR_TIMEOUT_SECONDS} seconds",
        f"{MAX_OCR_PDF_INPUT_BYTES // MIB} MiB input",
        f"{MAX_OCR_PDF_PAGES} selected pages",
        f"{MAX_OCR_PDF_TOTAL_PIXELS:,} total pixels",
        f"{MAX_OCR_PDF_OUTPUT_BYTES // MIB} MiB output",
        f"{MAX_OCR_PDF_TOTAL_SECONDS // 60}-minute total time limit",
        f"{MAX_OFFICE_INPUT_BYTES // MIB} MiB input",
        f"{MAX_ZIP_ENTRIES:,} ZIP entries",
        f"{MAX_MEMBER_BYTES // MIB} MiB per package member",
        f"{MAX_TOTAL_UNCOMPRESSED_BYTES // MIB} MiB combined uncompressed package size",
        f"{MAX_COMPRESSION_RATIO}:1",
        f"{MAX_XML_BYTES // MIB} MiB per XML part",
        f"{MAX_OFFICE_OUTPUT_BYTES // MIB} MiB output",
        f"{MAX_WORKSHEET_ROWS:,} worksheet rows",
        f"{MAX_WORKSHEET_COLUMNS:,} columns",
        f"{MAX_WORKSHEET_CELLS:,} cells per worksheet",
        f"{MAX_WORKBOOK_CELLS:,} expanded cells per workbook",
        f"{MAX_TEXT_BYTES // MIB} MiB input",
        f"{MAX_CSV_ROWS:,} CSV rows",
        f"{MAX_CSV_COLUMNS:,} columns per CSV row",
        f"{MAX_CSV_FIELD_CHARS // MIB} MiB per CSV field",
        f"{MAX_TEXT_OUTPUT_BYTES // MIB} MiB converted output",
        f"{DEFAULT_MAX_INPUT_BYTES // MIB} MiB by default",
        f"{ConversionService.MAX_TOTAL_INPUT_BYTES // (1024 ** 3)} GiB combined input bytes",
        f"{MAX_BATCH_FILES} input files in each conversion workspace",
        f"{MAX_SETTINGS_BYTES // MIB} MiB",
        f"record-count retention defaults to {_DEFAULT_MAX_HISTORY_ENTRIES:,}",
        "is configurable from 100 to 10,000",
    ],
)
def test_scope_matrix_tracks_implementation_resource_limits(fragment: str) -> None:
    assert fragment in MATRIX_NORMALIZED


def test_scope_matrix_explicitly_limits_formats_and_marks_pending_acceptance() -> None:
    required_statements = (
        "**Matrix ID:** IUC-SCOPE-3.0.0 / revision 1.0.2",
        "PDF render output is **PNG, JPEG or WEBP only**",
        "**Detection-only / no converter in 3.0.0:**",
        "Implemented — acceptance pending",
        "five-example Pyidaungsu corpus is synthetic",
        "There is no hard process-RAM ceiling",
        "Explicitly excluded from application version 3.0.0",
    )
    for statement in required_statements:
        assert statement in MATRIX_NORMALIZED
