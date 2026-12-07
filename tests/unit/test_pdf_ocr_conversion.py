"""Tests for bounded, multi-page searchable PDF OCR."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("PIL")

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

from app.core.errors import ConversionError, OutputExistsError
from app.engines.base import ConversionRequest
from app.engines.builtin import create_default_engine_registry
from app.engines.ocr.pdf_conversion import PdfOCRConversionEngine
from app.jobs.errors import JobCancelledError


class FakeOCR:
    def __init__(self):
        self.calls: list[tuple[Path, int]] = []

    def _resolve_runtime(self):
        return object()

    def _run_tesseract(
        self,
        runtime,
        input_path,
        output_base,
        languages,
        psm,
        workspace,
        timeout_seconds,
        cancellation_check,
        output_format,
    ):
        from PIL import Image

        with Image.open(input_path) as image:
            self.calls.append((input_path, int(image.info["dpi"][0])))
            assert image.mode == "RGB"
            assert image.format == "PNG"
        assert output_format == "pdf"
        assert languages in {"eng", "mya", "eng+mya"}
        assert 5 <= timeout_seconds <= 300
        if cancellation_check is not None:
            cancellation_check()
        writer = PdfWriter()
        writer.add_blank_page(width=612, height=792)
        writer.write(output_base.with_suffix(".pdf"))


def _source_pdf(path: Path, pages: int = 2) -> Path:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    writer.write(path)
    return path


def _request(source: Path, output: Path, **options) -> ConversionRequest:
    return ConversionRequest(
        source,
        output,
        options={
            "operation": "ocr_pdf",
            "languages": "mya",
            "psm": 6,
            **options,
        },
    )


def test_pdf_ocr_renders_selected_pages_and_publishes_verified_searchable_pdf(tmp_path):
    source = _source_pdf(tmp_path / "source.pdf", pages=2)
    output = tmp_path / "searchable.pdf"
    fake = FakeOCR()
    engine = PdfOCRConversionEngine(fake)

    result = engine.convert(
        _request(source, output, page_start=2, page_end=2, dpi=150)
    )

    assert result.engine_id == "tesseract-pdf-ocr"
    assert result.bytes_written == output.stat().st_size
    assert output.is_file()
    assert len(fake.calls) == 1
    assert fake.calls[0][1] == 150
    reader = PdfReader(output)
    assert len(reader.pages) == 1
    reader.close()


def test_pdf_ocr_processes_all_pages_and_preserves_source(tmp_path):
    source = _source_pdf(tmp_path / "source.pdf", pages=2)
    original = source.read_bytes()
    output = tmp_path / "searchable.pdf"
    fake = FakeOCR()
    engine = PdfOCRConversionEngine(fake)

    engine.convert(_request(source, output))

    assert len(fake.calls) == 2
    assert source.read_bytes() == original
    assert len(PdfReader(output).pages) == 2


def test_pdf_ocr_enforces_selected_page_limit(tmp_path):
    source = _source_pdf(tmp_path / "source.pdf", pages=2)
    fake = FakeOCR()
    engine = PdfOCRConversionEngine(fake, max_pages=1)

    with pytest.raises(ConversionError, match="At most 1 pages"):
        engine.convert(_request(source, tmp_path / "out.pdf"))

    assert not (tmp_path / "out.pdf").exists()
    assert fake.calls == []


def test_pdf_ocr_rejects_invalid_dpi_before_starting_tesseract(tmp_path):
    source = _source_pdf(tmp_path / "source.pdf", pages=1)
    fake = FakeOCR()
    engine = PdfOCRConversionEngine(fake)

    with pytest.raises(ConversionError, match="DPI"):
        engine.convert(_request(source, tmp_path / "out.pdf", dpi=301))

    assert fake.calls == []


def test_pdf_ocr_cancellation_never_leaves_partial_output(tmp_path):
    source = _source_pdf(tmp_path / "source.pdf", pages=1)
    output = tmp_path / "out.pdf"
    fake = FakeOCR()
    engine = PdfOCRConversionEngine(fake)

    def cancel():
        raise JobCancelledError("cancelled by test")

    request = ConversionRequest(
        source,
        output,
        options={"operation": "ocr_pdf", "languages": "mya", "psm": 6},
        cancellation_check=cancel,
    )
    with pytest.raises(JobCancelledError):
        engine.convert(request)

    assert not output.exists()
    assert fake.calls == []



def test_pdf_ocr_does_not_copy_source_page_annotations_or_actions(tmp_path):
    source = tmp_path / "source-with-link.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.add_annotation(
        page_number=0,
        annotation=DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Link"),
                NameObject("/Rect"): ArrayObject(
                    [NumberObject(0), NumberObject(0), NumberObject(120), NumberObject(40)]
                ),
                NameObject("/A"): DictionaryObject(
                    {
                        NameObject("/S"): NameObject("/URI"),
                        NameObject("/URI"): TextStringObject("https://example.invalid/"),
                    }
                ),
            }
        ),
    )
    writer.write(source)
    original = PdfReader(source)
    assert "/Annots" in original.pages[0]
    original.close()

    output = tmp_path / "sanitized-searchable.pdf"
    engine = PdfOCRConversionEngine(FakeOCR())
    engine.convert(_request(source, output))

    sanitized = PdfReader(output)
    assert "/Annots" not in sanitized.pages[0]
    sanitized.close()


def test_pdf_ocr_never_overwrites_an_existing_output(tmp_path):
    source = _source_pdf(tmp_path / "source.pdf", pages=1)
    output = tmp_path / "out.pdf"
    output.write_bytes(b"keep-existing")
    engine = PdfOCRConversionEngine(FakeOCR())

    with pytest.raises(OutputExistsError):
        engine.convert(_request(source, output))

    assert output.read_bytes() == b"keep-existing"


def test_engine_registry_routes_pdf_ocr_to_the_dedicated_engine():
    registry = create_default_engine_registry()
    engine = registry.find(
        "pdf",
        "pdf",
        options={"operation": "ocr_pdf", "languages": "eng+mya"},
    )
    assert isinstance(engine, PdfOCRConversionEngine)


def test_pdf_ocr_option_default_uses_benchmark_guided_psm_11():
    options = PdfOCRConversionEngine._validate_options({"operation": "ocr_pdf"})
    assert options["psm"] == 11
    assert options["languages"] == "eng+mya"
