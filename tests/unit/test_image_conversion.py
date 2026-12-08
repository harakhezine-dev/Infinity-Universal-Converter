"""Regression tests for the built-in Pillow raster image converter."""

from pathlib import Path
import struct
import zlib

import pytest

pytest.importorskip("PIL")
from PIL import Image

from app.core.errors import ConversionError, OutputExistsError
from app.jobs import JobCancelledError
from app.engines.base import ConversionRequest
from app.engines.builtin import create_default_engine_registry
from app.engines.image import ImageConversionEngine
from app.services.conversion_service import ConversionService


def make_image(
    path: Path,
    image_format: str = "PNG",
    mode: str = "RGB",
    color=None,
) -> None:
    color = color or (
        (220, 30, 80, 120) if mode == "RGBA" else (20, 120, 220)
    )
    image = Image.new(mode, (8, 6), color)
    image.save(path, format=image_format)
    image.close()


@pytest.mark.parametrize(
    ("source_ext", "source_format"),
    [
        (".png", "PNG"),
        (".jpg", "JPEG"),
        (".jpeg", "JPEG"),
        (".webp", "WEBP"),
        (".bmp", "BMP"),
        (".tif", "TIFF"),
        (".tiff", "TIFF"),
    ],
)
def test_engine_reads_all_supported_raster_inputs(
    tmp_path, source_ext, source_format
):
    source = tmp_path / f"source{source_ext}"
    output = tmp_path / "result.png"
    make_image(source, source_format)

    result = ImageConversionEngine().convert(
        ConversionRequest(source, output)
    )

    assert result.engine_id == "pillow-raster"
    assert result.bytes_written == output.stat().st_size > 0
    with Image.open(output) as converted:
        assert converted.format == "PNG"
        assert converted.size == (8, 6)


@pytest.mark.parametrize(
    ("output_ext", "expected_format"),
    [
        (".png", "PNG"),
        (".jpg", "JPEG"),
        (".jpeg", "JPEG"),
        (".webp", "WEBP"),
        (".bmp", "BMP"),
        (".tif", "TIFF"),
        (".tiff", "TIFF"),
    ],
)
def test_engine_writes_all_supported_raster_outputs(
    tmp_path, output_ext, expected_format
):
    source = tmp_path / "source.png"
    output = tmp_path / f"result{output_ext}"
    make_image(source)

    ImageConversionEngine().convert(ConversionRequest(source, output))

    with Image.open(output) as converted:
        assert converted.format == expected_format
        assert converted.size == (8, 6)


def test_jpeg_transparency_is_composited_on_selected_background(tmp_path):
    source = tmp_path / "alpha.png"
    output = tmp_path / "opaque.jpg"
    make_image(source, mode="RGBA", color=(0, 0, 255, 0))

    ImageConversionEngine().convert(
        ConversionRequest(
            source,
            output,
            options={"background": "#FF0000", "quality": 100},
        )
    )

    with Image.open(output) as converted:
        red, green, blue = converted.convert("RGB").getpixel((2, 2))
    assert red > 220 and green < 35 and blue < 35


def test_engine_rejects_extension_content_mismatch(tmp_path):
    source = tmp_path / "fake.jpg"
    output = tmp_path / "out.png"
    make_image(source, "PNG")

    with pytest.raises(ConversionError, match="does not match"):
        ImageConversionEngine().convert(
            ConversionRequest(source, output)
        )
    assert not output.exists()


def test_engine_rejects_corrupt_input(tmp_path):
    source = tmp_path / "broken.png"
    source.write_bytes(b"not an image")

    with pytest.raises(ConversionError, match="valid supported image"):
        ImageConversionEngine().convert(
            ConversionRequest(source, tmp_path / "out.png")
        )


def test_engine_enforces_pixel_safety_limit(tmp_path):
    source = tmp_path / "large.png"
    make_image(source)

    with pytest.raises(ConversionError, match="pixel safety limit"):
        ImageConversionEngine(max_pixels=10).convert(
            ConversionRequest(source, tmp_path / "out.png")
        )


def test_multi_frame_tiff_requires_explicit_frame_selection(tmp_path):
    source = tmp_path / "multi.tiff"
    output = tmp_path / "selected.png"
    first = Image.new("RGB", (4, 4), "red")
    second = Image.new("RGB", (4, 4), "blue")
    first.save(
        source,
        format="TIFF",
        save_all=True,
        append_images=[second],
    )
    first.close()
    second.close()

    with pytest.raises(ConversionError, match="multiple frames/pages"):
        ImageConversionEngine().convert(
            ConversionRequest(source, output)
        )

    result = ImageConversionEngine().convert(
        ConversionRequest(source, output, options={"frame_index": 1})
    )
    assert result.bytes_written == output.stat().st_size
    with Image.open(output) as selected:
        assert selected.convert("RGB").getpixel((0, 0))[2] > 200


def test_frame_index_out_of_range_is_rejected(tmp_path):
    source = tmp_path / "one.png"
    make_image(source)

    with pytest.raises(ConversionError, match="frame_index must be between"):
        ImageConversionEngine().convert(
            ConversionRequest(
                source,
                tmp_path / "out.png",
                options={"frame_index": 3},
            )
        )


@pytest.mark.parametrize(
    "options",
    [
        {"quality": True},
        {"quality": 101},
        {"background": "red"},
        {"lossless": "yes"},
        {"unknown": 1},
    ],
)
def test_engine_rejects_invalid_options(tmp_path, options):
    source = tmp_path / "source.png"
    make_image(source)

    with pytest.raises(ConversionError):
        ImageConversionEngine().convert(
            ConversionRequest(
                source, tmp_path / "out.jpg", options=options
            )
        )


def test_engine_refuses_existing_output_without_overwrite(tmp_path):
    source = tmp_path / "source.png"
    output = tmp_path / "out.png"
    make_image(source)
    output.write_bytes(b"keep")

    with pytest.raises(OutputExistsError):
        ImageConversionEngine().convert(
            ConversionRequest(source, output)
        )
    assert output.read_bytes() == b"keep"


def test_converter_strips_exif_metadata_by_default(tmp_path):
    source = tmp_path / "metadata.jpg"
    output = tmp_path / "clean.png"
    exif = Image.Exif()
    exif[270] = "private document description"
    image = Image.new("RGB", (8, 6), "white")
    image.save(source, format="JPEG", exif=exif)
    image.close()

    ImageConversionEngine().convert(
        ConversionRequest(source, output)
    )

    with Image.open(output) as converted:
        assert not converted.info.get("exif")


def test_default_registry_registers_raster_engine():
    registry = create_default_engine_registry()

    assert registry.find("png", "jpg").engine_id == "pillow-raster"
    assert registry.find("tiff", "webp").engine_id == "pillow-raster"


def test_default_registry_image_conversion_uses_conversion_service(tmp_path):
    source = tmp_path / "source.png"
    output = tmp_path / "converted.jpg"
    make_image(source)

    result = ConversionService(create_default_engine_registry()).convert(
        ConversionRequest(source, output)
    )

    assert result.engine_id == "pillow-raster"
    assert result.bytes_written == output.stat().st_size
    with Image.open(output) as converted:
        assert converted.format == "JPEG"
    assert source.exists()


def test_engine_does_not_modify_source(tmp_path):
    source = tmp_path / "source.png"
    output = tmp_path / "converted.webp"
    make_image(source)
    original = source.read_bytes()

    ImageConversionEngine().convert(
        ConversionRequest(source, output)
    )

    assert source.read_bytes() == original



def test_cancel_check_after_encoding_removes_partial_output(tmp_path):
    source = tmp_path / "source.png"
    output = tmp_path / "partial.jpg"
    make_image(source)
    checks = {"count": 0}

    def cancel_after_save():
        checks["count"] += 1
        if checks["count"] == 4:
            from app.jobs import JobCancelledError
            raise JobCancelledError("test cancellation")

    with pytest.raises(JobCancelledError, match="test cancellation"):
        ImageConversionEngine().convert(
            ConversionRequest(
                source,
                output,
                cancellation_check=cancel_after_save,
            )
        )

    assert not output.exists()



def _write_png_header_only(path: Path, width: int, height: int) -> None:
    """Write a PNG IHDR sufficient for Pillow to detect decompression bombs."""
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    chunk = b"IHDR" + header
    def chunk(kind: bytes, payload: bytes) -> bytes:
        content = kind + payload
        return (
            struct.pack(">I", len(payload))
            + content
            + struct.pack(">I", zlib.crc32(content) & 0xFFFFFFFF)
        )

    path.write_bytes(
        bytes((0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A))
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b""))
        + chunk(b"IEND", b"")
    )


def test_engine_rejects_pillow_decompression_bomb_before_decode(tmp_path):
    source = tmp_path / "decompression-bomb.png"
    _write_png_header_only(source, width=10_000, height=10_000)

    with pytest.raises(ConversionError, match="safe decoding limit"):
        ImageConversionEngine().convert(ConversionRequest(source, tmp_path / "out.png"))

    assert not (tmp_path / "out.png").exists()
