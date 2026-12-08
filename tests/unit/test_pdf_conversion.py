"""Regression tests for PDF rendering, manipulation, merge and image-to-PDF."""

from io import BytesIO
from pathlib import Path
import zipfile

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("PIL")

from PIL import Image
from pypdf import PdfReader, PdfWriter

from app.core.errors import ConversionError
from app.engines.base import ConversionRequest
from app.engines.builtin import create_default_engine_registry
from app.engines.pdf import PdfConversionEngine
from app.engines.pdf import conversion as pdf_conversion
from app.security.errors import FileSizeLimitError
from app.security.path_validator import PathValidator
from app.services.conversion_service import ConversionService


def make_pdf(path: Path, pages: int = 2, size=(72, 72)) -> None:
    writer = PdfWriter()
    for index in range(pages):
        writer.add_blank_page(width=size[0], height=size[1])
    writer.add_metadata({"/Title": "IUC test document"})
    writer.write(path)


def make_image(path: Path, color: str) -> None:
    image = Image.new("RGB", (12, 8), color)
    image.save(path, format="PNG")
    image.close()


def run_engine(source, output, **options):
    return PdfConversionEngine().convert(
        ConversionRequest(Path(source), Path(output), options=options)
    )


def test_pdf_to_images_renders_all_pages_to_verified_zip(tmp_path):
    source = tmp_path / "sample.pdf"
    output = tmp_path / "rendered.zip"
    make_pdf(source, pages=2)

    result = run_engine(
        source,
        output,
        operation="render",
        dpi=72,
        image_format="png",
    )

    assert result.engine_id == "pypdf-pdfium"
    with zipfile.ZipFile(output) as archive:
        assert archive.testzip() is None
        assert archive.namelist() == [
            "page-0001.png",
            "page-0002.png",
            "manifest.json",
        ]
        for name in ("page-0001.png", "page-0002.png"):
            with Image.open(BytesIO(archive.read(name))) as rendered:
                assert rendered.size == (72, 72)
                assert rendered.format == "PNG"


def test_pdf_render_obeys_inclusive_page_range(tmp_path):
    source = tmp_path / "sample.pdf"
    output = tmp_path / "selected.zip"
    make_pdf(source, pages=3)

    run_engine(
        source,
        output,
        operation="render",
        page_start=2,
        page_end=3,
        dpi=72,
    )

    with zipfile.ZipFile(output) as archive:
        assert archive.namelist() == [
            "page-0002.png",
            "page-0003.png",
            "manifest.json",
        ]


def test_pdf_split_creates_one_pdf_per_page_in_zip(tmp_path):
    source = tmp_path / "sample.pdf"
    output = tmp_path / "split.zip"
    make_pdf(source, pages=3)

    run_engine(source, output, operation="split", page_start=1, page_end=2)

    with zipfile.ZipFile(output) as archive:
        assert archive.namelist() == [
            "page-0001.pdf",
            "page-0002.pdf",
            "manifest.json",
        ]
        for name in ("page-0001.pdf", "page-0002.pdf"):
            reader = PdfReader(BytesIO(archive.read(name)))
            assert len(reader.pages) == 1


def test_pdf_extract_writes_selected_pages_as_one_pdf(tmp_path):
    source = tmp_path / "sample.pdf"
    output = tmp_path / "extract.pdf"
    make_pdf(source, pages=4)

    run_engine(source, output, operation="extract", page_start=2, page_end=3)

    reader = PdfReader(output)
    assert len(reader.pages) == 2
    assert reader.metadata.title == "IUC test document"


def test_pdf_compress_rewrites_pdf_without_losing_pages(tmp_path):
    source = tmp_path / "sample.pdf"
    output = tmp_path / "compressed.pdf"
    make_pdf(source, pages=3)

    result = run_engine(source, output, operation="compress")

    assert result.bytes_written == output.stat().st_size
    assert len(PdfReader(output).pages) == 3


def test_pdf_merge_combines_all_validated_inputs(tmp_path):
    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"
    output = tmp_path / "merged.pdf"
    make_pdf(first, pages=2)
    make_pdf(second, pages=3)

    result = ConversionService(create_default_engine_registry()).convert(
        ConversionRequest(
            first,
            output,
            options={"operation": "merge"},
            additional_input_paths=(second,),
        )
    )

    assert result.bytes_written == output.stat().st_size
    assert len(PdfReader(output).pages) == 5
    assert first.exists() and second.exists()


def test_image_to_pdf_combines_multiple_images_in_order(tmp_path):
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    output = tmp_path / "images.pdf"
    make_image(first, "red")
    make_image(second, "blue")

    result = ConversionService(create_default_engine_registry()).convert(
        ConversionRequest(
            first,
            output,
            options={"operation": "images_to_pdf", "dpi": 150},
            additional_input_paths=(second,),
        )
    )

    assert result.bytes_written == output.stat().st_size
    reader = PdfReader(output)
    assert len(reader.pages) == 2
    assert first.exists() and second.exists()


def test_encrypted_pdf_requires_correct_password(tmp_path):
    source = tmp_path / "locked.pdf"
    output = tmp_path / "rendered.zip"
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.encrypt("correct-password")
    writer.write(source)

    with pytest.raises(ConversionError, match="password"):
        run_engine(source, output, operation="render", dpi=72)

    with pytest.raises(ConversionError):
        run_engine(
            source,
            output,
            operation="render",
            dpi=72,
            password="incorrect-password",
        )

    run_engine(
        source,
        output,
        operation="render",
        dpi=72,
        password="correct-password",
    )
    assert output.is_file()



def test_aes_encrypted_pdf_requires_correct_password(tmp_path):
    source = tmp_path / "aes-locked.pdf"
    output = tmp_path / "aes-rendered.zip"
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.encrypt("correct-password", algorithm="AES-256-R5")
    writer.write(source)

    with pytest.raises(ConversionError, match="password"):
        run_engine(source, output, operation="render", dpi=72)

    with pytest.raises(ConversionError):
        run_engine(
            source,
            output,
            operation="render",
            dpi=72,
            password="incorrect-password",
        )

    result = run_engine(
        source,
        output,
        operation="render",
        dpi=72,
        password="correct-password",
    )
    assert result.bytes_written == output.stat().st_size
    with zipfile.ZipFile(output) as archive:
        assert archive.testzip() is None
        assert "page-0001.png" in archive.namelist()


@pytest.mark.parametrize(
    "options",
    [
        {"operation": "render", "dpi": 0},
        {"operation": "render", "dpi": 301},
        {"operation": "render", "image_format": "exe"},
        {"operation": "extract", "page_start": 0},
        {"operation": "extract", "page_start": 3, "page_end": 2},
        {"operation": "unknown"},
    ],
)
def test_pdf_rejects_invalid_options_and_ranges(tmp_path, options):
    source = tmp_path / "sample.pdf"
    output = tmp_path / ("out.zip" if options.get("operation") == "render" else "out.pdf")
    make_pdf(source, pages=2)

    with pytest.raises(ConversionError):
        run_engine(source, output, **options)


def test_pdf_rejects_invalid_header(tmp_path):
    source = tmp_path / "fake.pdf"
    source.write_bytes(b"not a PDF document")

    with pytest.raises(ConversionError, match="PDF header"):
        run_engine(source, tmp_path / "out.pdf", operation="extract")


def test_pdf_render_rejects_excessive_page_dimensions(tmp_path):
    source = tmp_path / "huge-page.pdf"
    output = tmp_path / "render.zip"
    make_pdf(source, pages=1, size=(20_000, 20_000))

    with pytest.raises(ConversionError, match="pixel safety limit"):
        PdfConversionEngine(max_render_page_pixels=100_000).convert(
            ConversionRequest(
                source,
                output,
                options={"operation": "render", "dpi": 72},
            )
        )


def test_image_to_pdf_rejects_extension_content_mismatch(tmp_path):
    fake = tmp_path / "fake.jpg"
    make_image(fake, "red")

    with pytest.raises(ConversionError, match="extension"):
        run_engine(fake, tmp_path / "out.pdf", operation="images_to_pdf")


def test_image_to_pdf_rejects_multiframe_image(tmp_path):
    source = tmp_path / "multi.tiff"
    first = Image.new("RGB", (8, 8), "red")
    second = Image.new("RGB", (8, 8), "blue")
    first.save(source, format="TIFF", save_all=True, append_images=[second])
    first.close()
    second.close()

    with pytest.raises(ConversionError, match="Multi-frame"):
        run_engine(source, tmp_path / "out.pdf", operation="images_to_pdf")


def test_default_registry_registers_pdf_tools():
    registry = create_default_engine_registry()

    assert registry.find("pdf", "zip").engine_id == "pypdf-pdfium"
    assert registry.find("pdf", "pdf").engine_id == "pypdf-pdfium"
    assert registry.find("png", "pdf").engine_id == "pypdf-pdfium"



def test_pdf_source_page_count_limit_is_enforced(tmp_path, monkeypatch):
    source = tmp_path / "too-many-pages.pdf"
    make_pdf(source, pages=2)
    monkeypatch.setattr(pdf_conversion, "MAX_PDF_PAGES", 1)

    with pytest.raises(ConversionError, match="page processing limit"):
        run_engine(source, tmp_path / "out.pdf", operation="extract")


def test_oversized_pdf_is_rejected_by_service_before_pdf_parser(tmp_path):
    source = tmp_path / "oversized.pdf"
    output = tmp_path / "rendered.zip"
    make_pdf(source, pages=1)
    assert source.stat().st_size > 32

    service = ConversionService(
        create_default_engine_registry(),
        path_validator=PathValidator(max_input_bytes=32),
    )
    with pytest.raises(FileSizeLimitError):
        service.convert(
            ConversionRequest(
                source,
                output,
                options={"operation": "render", "dpi": 72},
            )
        )

    assert source.is_file()
    assert not output.exists()
    assert not list(tmp_path.glob(".infinity-converter-*"))



def test_pdf_merge_preserves_source_order_and_page_geometry(tmp_path):
    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"
    output = tmp_path / "merged.pdf"
    make_pdf(first, pages=2, size=(72, 72))
    make_pdf(second, pages=3, size=(100, 80))

    result = ConversionService(create_default_engine_registry()).convert(
        ConversionRequest(
            first, output, options={"operation": "merge"},
            additional_input_paths=(second,),
        )
    )

    merged = PdfReader(output, strict=True)
    assert len(merged.pages) == 5
    dimensions = [
        (float(page.mediabox.width), float(page.mediabox.height))
        for page in merged.pages
    ]
    assert dimensions == [(72.0, 72.0)] * 2 + [(100.0, 80.0)] * 3
    assert result.bytes_written == output.stat().st_size
    assert first.is_file() and second.is_file()


def test_pdf_merge_accepts_encrypted_sources_with_ephemeral_password(tmp_path):
    first = tmp_path / "locked-first.pdf"
    second = tmp_path / "locked-second.pdf"
    output = tmp_path / "merged.pdf"
    for path, count in ((first, 1), (second, 2)):
        writer = PdfWriter()
        for _ in range(count):
            writer.add_blank_page(width=72, height=72)
        writer.encrypt("merge-secret")
        writer.write(path)

    result = ConversionService(create_default_engine_registry()).convert(
        ConversionRequest(
            first, output,
            options={"operation": "merge", "password": "merge-secret"},
            additional_input_paths=(second,),
        )
    )

    assert result.bytes_written == output.stat().st_size
    assert len(PdfReader(output, strict=True).pages) == 3


def test_pdf_merge_rejects_malformed_secondary_input_without_publishing(tmp_path):
    first = tmp_path / "first.pdf"
    malformed = tmp_path / "malformed.pdf"
    output = tmp_path / "merged.pdf"
    make_pdf(first, pages=1)
    malformed.write_bytes(b"%PDF-1.7\\nnot a structurally valid PDF")

    with pytest.raises(ConversionError):
        ConversionService(create_default_engine_registry()).convert(
            ConversionRequest(
                first, output, options={"operation": "merge"},
                additional_input_paths=(malformed,),
            )
        )

    assert first.is_file() and malformed.is_file()
    assert not output.exists()
    assert not list(tmp_path.glob(".infinity-converter-*"))


def test_pdf_merge_stress_at_maximum_input_file_count(tmp_path):
    """Exercise repeated worker-isolated merges near the documented file/page limits."""
    sources = []
    total_pages = 0
    for index in range(51):
        source = tmp_path / f"source-{index:02d}.pdf"
        pages = 25
        make_pdf(source, pages=pages, size=(72 + index, 72))
        sources.append(source)
        total_pages += pages

    service = ConversionService(create_default_engine_registry())
    for iteration in range(2):
        output = tmp_path / f"merged-stress-{iteration}.pdf"
        result = service.convert(
            ConversionRequest(
                sources[0],
                output,
                options={"operation": "merge"},
                additional_input_paths=tuple(sources[1:]),
            )
        )
        reader = PdfReader(output, strict=True)
        assert len(reader.pages) == total_pages == 1275
        assert result.bytes_written == output.stat().st_size
        # Each input has a distinct page width, so this verifies stable input
        # ordering across all 51 source files and all pages in each source.
        widths = [float(page.mediabox.width) for page in reader.pages]
        expected_widths = [
            float(72 + source_index)
            for source_index in range(51)
            for _ in range(25)
        ]
        assert widths == expected_widths
        assert all(source.is_file() for source in sources)
        assert not list(tmp_path.glob(".infinity-converter-*"))
        reader.close()
