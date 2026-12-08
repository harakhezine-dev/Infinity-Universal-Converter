"""Security and process-lifecycle tests for bundled offline image OCR."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
import shutil
import stat
from pathlib import Path
import struct
import zlib

import pytest

pytest.importorskip("PIL")
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.core.errors import ConversionError, OutputExistsError, UnsupportedConversionError
from app.engines.base import ConversionRequest
from app.engines.builtin import create_default_engine_registry
from app.engines.ocr import OCRConversionEngine, TesseractRuntime
from app.engines.ocr import conversion as ocr_conversion
from app.jobs.errors import JobCancelledError


def _write_searchable_pdf(path: Path, text: str = "OCR SEARCHABLE PDF") -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = writer._add_object(
        DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        })
    )
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
    })
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 50 750 Td ({text}) Tj ET".encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    with path.open("wb") as output:
        writer.write(output)


class _CompletedProcess:
    def __init__(
        self,
        args,
        kwargs,
        *,
        return_code=0,
        text="Detected English / မြန်မာစာ\n",
        write_output=True,
    ):
        self.args = args
        self.kwargs = kwargs
        self.return_code = return_code
        self.terminated = False
        if write_output:
            output_base = Path(args[2])
            output_format = "pdf" if args[-1] == "pdf" else "txt"
            if output_format == "pdf":
                _write_searchable_pdf(output_base.with_suffix(".pdf"))
            else:
                output_base.with_suffix(".txt").write_text(text, encoding="utf-8")

    def poll(self):
        return self.return_code


class _RunningProcess:
    def __init__(self, args, kwargs):
        self.args = args
        self.kwargs = kwargs
        self.return_code = None
        self.terminated = False

    def poll(self):
        return self.return_code

    def terminate(self):
        self.terminated = True
        self.return_code = 1

    def wait(self, timeout=None):
        return self.return_code

    def kill(self):
        self.terminated = True
        self.return_code = -9


def _runtime(tmp_path: Path) -> TesseractRuntime:
    root = tmp_path / "ocr-runtime"
    tessdata = root / "tessdata"
    tessdata.mkdir(parents=True)
    executable = root / "tesseract.exe"
    executable.write_bytes(b"test executable placeholder")
    (tessdata / "eng.traineddata").write_bytes(b"english test model")
    (tessdata / "mya.traineddata").write_bytes(b"myanmar test model")
    (tessdata / "osd.traineddata").write_bytes(b"orientation test model")
    configs = tessdata / "configs"
    configs.mkdir()
    (configs / "pdf").write_text("test PDF config", encoding="utf-8")
    (configs / "txt").write_text("test TXT config", encoding="utf-8")
    return TesseractRuntime(root, executable, tessdata, {})


def _png(path: Path, *, size=(32, 18), color="white") -> Path:
    Image.new("RGB", size, color=color).save(path, format="PNG")
    return path


def _request(source: Path, output: Path, **options) -> ConversionRequest:
    return ConversionRequest(source, output, options=options)


def test_default_registry_routes_pdf_and_searchable_ocr_without_ambiguity():
    registry = create_default_engine_registry()
    assert registry.find("png", "txt").engine_id == "tesseract-bundled-ocr"
    assert registry.find("png", "pdf").engine_id == "pypdf-pdfium"
    assert registry.find(
        "png",
        "pdf",
        options={"operation": "ocr", "languages": "eng"},
    ).engine_id == "tesseract-bundled-ocr"
    with pytest.raises(UnsupportedConversionError):
        registry.find("pdf", "txt")


def test_ocr_requires_explicit_operation_for_searchable_pdf():
    engine = OCRConversionEngine()
    assert engine.can_convert("png", "txt")
    assert engine.can_convert(".jpeg", ".txt")
    assert not engine.can_convert("pdf", "txt")
    assert not engine.can_convert("png", "pdf")
    assert engine.can_convert_request(
        "png", "pdf", {"operation": "ocr", "languages": "eng"}
    )
    assert not engine.can_convert_request("png", "pdf", {"languages": "eng"})
    assert not engine.can_convert("docx", "txt")


def test_ocr_runs_bundled_engine_and_writes_utf8_text(tmp_path, monkeypatch):
    source = _png(tmp_path / "source.png")
    output = tmp_path / "result.txt"
    runtime = _runtime(tmp_path)
    calls = {}

    def fake_popen(args, **kwargs):
        calls["args"] = args
        calls["kwargs"] = kwargs
        return _CompletedProcess(args, kwargs)

    monkeypatch.setenv("SECRET_ENVIRONMENT_TOKEN", "must-not-leak")
    engine = OCRConversionEngine(runtime, popen_factory=fake_popen)

    result = engine.convert(_request(source, output, languages="eng+mya", psm=6))

    assert output.read_text(encoding="utf-8") == "Detected English / မြန်မာစာ\n"
    assert result.engine_id == "tesseract-bundled-ocr"
    assert result.bytes_written == output.stat().st_size
    assert calls["args"][0] == str(runtime.executable)
    assert calls["args"][1].endswith(".png")
    assert calls["args"][2].endswith("recognized")
    assert calls["args"][calls["args"].index("-l") + 1] == "eng+mya"
    assert calls["args"][calls["args"].index("--psm") + 1] == "6"
    assert "txt" not in calls["args"]
    assert calls["kwargs"]["shell"] is False
    assert calls["kwargs"]["stdin"] is not None
    assert "SECRET_ENVIRONMENT_TOKEN" not in calls["kwargs"]["env"]
    assert "PASSWORD" not in calls["kwargs"]["env"]


def test_ocr_normalizes_webp_and_transparent_pixels_to_png(tmp_path):
    source = tmp_path / "transparent.webp"
    image = Image.new("RGBA", (32, 24), (255, 0, 0, 0))
    image.save(source, format="WEBP")
    image.close()
    runtime = _runtime(tmp_path)
    observed = {}

    def fake_popen(args, **kwargs):
        with Image.open(args[1]) as normalized:
            observed["format"] = normalized.format
            observed["mode"] = normalized.mode
            observed["pixel"] = normalized.getpixel((0, 0))
        return _CompletedProcess(args, kwargs)

    output = tmp_path / "recognized.txt"
    engine = OCRConversionEngine(runtime, popen_factory=fake_popen)
    engine.convert(_request(source, output, languages="eng"))

    assert observed["format"] == "PNG"
    assert observed["mode"] == "RGB"
    assert observed["pixel"] == (255, 255, 255)
    assert output.is_file()


def test_ocr_writes_a_verified_searchable_pdf(tmp_path):
    source = _png(tmp_path / "source.png")
    output = tmp_path / "searchable.pdf"
    runtime = _runtime(tmp_path)
    calls = {}

    def fake_popen(args, **kwargs):
        calls["args"] = args
        return _CompletedProcess(args, kwargs)

    engine = OCRConversionEngine(runtime, popen_factory=fake_popen)
    result = engine.convert(
        _request(source, output, operation="ocr", languages="eng", psm=6)
    )

    reader = PdfReader(output, strict=True)
    assert len(reader.pages) == 1
    assert "OCR SEARCHABLE PDF" in reader.pages[0].extract_text()
    assert calls["args"][-1] == "pdf"
    assert result.bytes_written == output.stat().st_size


def test_ocr_rejects_searchable_pdf_without_text_layer(tmp_path):
    source = _png(tmp_path / "source.png")
    output = tmp_path / "empty.pdf"
    runtime = _runtime(tmp_path)

    def fake_popen(args, **kwargs):
        writer = PdfWriter()
        writer.add_blank_page(width=612, height=792)
        with Path(args[2]).with_suffix(".pdf").open("wb") as stream:
            writer.write(stream)
        return _CompletedProcess(args, kwargs, write_output=False)

    engine = OCRConversionEngine(runtime, popen_factory=fake_popen)
    with pytest.raises(ConversionError, match="searchable text"):
        engine.convert(
            _request(source, output, operation="ocr", languages="eng")
        )
    assert not output.exists()


def test_ocr_never_overwrites_existing_output(tmp_path):
    source = _png(tmp_path / "source.png")
    output = tmp_path / "result.txt"
    output.write_text("preserve existing output", encoding="utf-8")
    engine = OCRConversionEngine(_runtime(tmp_path))

    with pytest.raises(OutputExistsError):
        engine.convert(_request(source, output))

    assert output.read_text(encoding="utf-8") == "preserve existing output"


def test_ocr_rejects_unsupported_language_and_psm_before_process_start(tmp_path):
    source = _png(tmp_path / "source.png")
    runtime = _runtime(tmp_path)
    calls = {"count": 0}

    def fake_popen(*args, **kwargs):
        calls["count"] += 1
        return _CompletedProcess(args[0], kwargs)

    engine = OCRConversionEngine(runtime, popen_factory=fake_popen)
    with pytest.raises(ConversionError, match="languages"):
        engine.convert(_request(source, tmp_path / "language.txt", languages="eng+mya+osd"))
    with pytest.raises(ConversionError, match="segmentation"):
        engine.convert(_request(source, tmp_path / "psm.txt", psm=99))
    assert calls["count"] == 0


@pytest.mark.parametrize("psm", [1, 3, 4, 5, 6, 7, 11, 12, 13])
def test_ocr_accepts_supported_page_segmentation_modes(tmp_path, psm):
    source = _png(tmp_path / f"source-{psm}.png")
    runtime = _runtime(tmp_path / f"runtime-{psm}")
    calls = []

    def fake_popen(args, **kwargs):
        calls.append(args)
        return _CompletedProcess(args, kwargs)

    engine = OCRConversionEngine(runtime, popen_factory=fake_popen)
    engine.convert(
        _request(
            source,
            tmp_path / f"result-{psm}.txt",
            languages="mya",
            psm=psm,
        )
    )
    assert calls[0][calls[0].index("--psm") + 1] == str(psm)


def test_ocr_rejects_unknown_conversion_options(tmp_path):
    source = _png(tmp_path / "source.png")
    engine = OCRConversionEngine(_runtime(tmp_path))
    with pytest.raises(ConversionError, match="Unsupported OCR option"):
        engine.convert(_request(source, tmp_path / "out.txt", password="secret"))


def test_ocr_rejects_mismatched_extension_and_image_content(tmp_path):
    source = Image.new("RGB", (16, 16), color="white")
    wrong = tmp_path / "source.jpg"
    source.save(wrong, format="PNG")
    engine = OCRConversionEngine(_runtime(tmp_path))
    with pytest.raises(ConversionError, match="does not match"):
        engine.convert(_request(wrong, tmp_path / "out.txt"))


def test_ocr_rejects_images_above_pixel_limit(tmp_path):
    source = _png(tmp_path / "large.png", size=(64, 64))
    runtime = _runtime(tmp_path)
    calls = {"count": 0}

    def fake_popen(*args, **kwargs):
        calls["count"] += 1
        return _CompletedProcess(args[0], kwargs)

    engine = OCRConversionEngine(runtime, max_pixels=100, popen_factory=fake_popen)
    with pytest.raises(ConversionError, match="pixel safety limit"):
        engine.convert(_request(source, tmp_path / "out.txt"))
    assert calls["count"] == 0


def test_ocr_cancellation_terminates_child_and_publishes_no_output(tmp_path):
    source = _png(tmp_path / "source.png")
    output = tmp_path / "out.txt"
    runtime = _runtime(tmp_path)
    child = {}

    def fake_popen(args, **kwargs):
        child["process"] = _RunningProcess(args, kwargs)
        return child["process"]

    callbacks = {"count": 0}

    def cancel_after_process_starts():
        callbacks["count"] += 1
        if callbacks["count"] >= 6:
            raise JobCancelledError("cancel OCR job")

    engine = OCRConversionEngine(runtime, popen_factory=fake_popen)
    with pytest.raises(JobCancelledError, match="cancel OCR job"):
        engine.convert(
            ConversionRequest(
                source,
                output,
                cancellation_check=cancel_after_process_starts,
            )
        )

    assert child["process"].terminated is True
    assert not output.exists()


def test_ocr_does_not_delete_file_created_by_another_writer(tmp_path, monkeypatch):
    source = _png(tmp_path / "source.png")
    output = tmp_path / "result.txt"
    runtime = _runtime(tmp_path)

    def fake_popen(args, **kwargs):
        Path(args[2]).with_suffix(".txt").write_text("ok", encoding="utf-8")
        # Simulate another writer winning the destination race immediately
        # before the engine's O_EXCL create operation.
        output.write_text("other writer", encoding="utf-8")
        return _CompletedProcess(args, kwargs)

    engine = OCRConversionEngine(runtime, popen_factory=fake_popen)
    with pytest.raises(OutputExistsError):
        engine.convert(_request(source, output))
    assert output.read_text(encoding="utf-8") == "other writer"


def test_ocr_runtime_manifest_checks_all_required_core_hashes(tmp_path):
    root = tmp_path / "runtime"
    tessdata = root / "tessdata"
    (tessdata / "configs").mkdir(parents=True)
    files = {
        "tesseract.exe": b"binary",
        "tessdata/eng.traineddata": b"eng",
        "tessdata/mya.traineddata": b"mya",
        "tessdata/osd.traineddata": b"osd",
        "tessdata/configs/pdf": b"pdf config",
        "tessdata/configs/txt": b"txt config",
    }
    entries = {}
    for relative, payload in files.items():
        file_path = root / relative
        file_path.write_bytes(payload)
        entries[relative] = {
            "sha256": hashlib.sha256(payload).hexdigest(),
            "size": len(payload),
        }
    (root / "runtime-manifest.json").write_text(
        json.dumps({
            "runtime": "tesseract",
            "version": "5.5.5",
            "architecture": "x64",
            "languages": ["eng", "mya"],
            "auxiliary_languages": ["osd"],
            "model_variants": {"eng": "fast", "mya": "best", "osd": "fast"},
            "files": entries,
        }),
        encoding="utf-8",
    )

    runtime = TesseractRuntime.from_root(root)
    assert runtime.executable.is_file()
    assert runtime.tessdata.is_dir()


def test_ocr_runtime_manifest_rejects_unapproved_model_variants(tmp_path):
    runtime = _runtime(tmp_path)
    files = {
        name: {
            "sha256": hashlib.sha256((runtime.root / name).read_bytes()).hexdigest(),
            "size": (runtime.root / name).stat().st_size,
        }
        for name in (
            "tesseract.exe",
            "tessdata/eng.traineddata",
            "tessdata/mya.traineddata",
            "tessdata/osd.traineddata",
            "tessdata/configs/pdf",
            "tessdata/configs/txt",
        )
    }
    manifest = {
        "runtime": "tesseract",
        "version": "5.5.5",
        "architecture": "x64",
        "languages": ["eng", "mya"],
        "auxiliary_languages": ["osd"],
        "model_variants": {"eng": "fast", "mya": "fast", "osd": "fast"},
        "files": files,
    }
    (runtime.root / "runtime-manifest.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    with pytest.raises(ConversionError, match="model variants"):
        TesseractRuntime.from_root(runtime.root)


def test_ocr_runtime_manifest_rejects_modified_language_data(tmp_path):
    runtime = _runtime(tmp_path)
    (runtime.root / "runtime-manifest.json").write_text(
        json.dumps({
            "runtime": "tesseract",
            "version": "5.5.5",
            "architecture": "x64",
            "languages": ["eng", "mya"],
            "auxiliary_languages": ["osd"],
            "model_variants": {"eng": "fast", "mya": "best", "osd": "fast"},
            "files": {
                name: {
                    "sha256": hashlib.sha256((runtime.root / name).read_bytes()).hexdigest(),
                    "size": (runtime.root / name).stat().st_size,
                }
                for name in (
                    "tesseract.exe",
                    "tessdata/eng.traineddata",
                    "tessdata/mya.traineddata",
                    "tessdata/osd.traineddata",
                    "tessdata/configs/pdf",
                    "tessdata/configs/txt",
                )
            },
        }),
        encoding="utf-8",
    )
    (runtime.tessdata / "mya.traineddata").write_bytes(
        b"X" * len(b"myanmar test model")
    )

    with pytest.raises(ConversionError, match="integrity validation"):
        TesseractRuntime.from_root(runtime.root)


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlink fixture semantics")
def test_ocr_rejects_symlink_input(tmp_path):
    original = _png(tmp_path / "original.png")
    link = tmp_path / "link.png"
    try:
        link.symlink_to(original)
    except OSError:
        pytest.skip("Symlink creation is not permitted")
    engine = OCRConversionEngine(_runtime(tmp_path))
    with pytest.raises(ConversionError, match="non-link"):
        engine.convert(_request(link, tmp_path / "out.txt"))
    assert original.is_file()


def test_ocr_runtime_missing_fails_closed(tmp_path):
    source = _png(tmp_path / "source.png")
    engine = OCRConversionEngine()
    with pytest.raises(ConversionError, match="not installed"):
        engine.convert(_request(source, tmp_path / "out.txt"))


def test_ocr_option_default_uses_benchmark_guided_psm_11():
    languages, psm, timeout = OCRConversionEngine._validate_options({}, 180)
    assert languages == "eng+mya"
    assert psm == 11
    assert timeout == 180



def _write_ocr_png_header_only(path: Path, width: int, height: int) -> None:
    """Write only a PNG IHDR so Pillow can reject dimensions before decode."""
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


def test_ocr_rejects_pillow_decompression_bomb_before_starting_tesseract(tmp_path):
    source = tmp_path / "decompression-bomb.png"
    _write_ocr_png_header_only(source, width=10_000, height=10_000)
    runtime = _runtime(tmp_path)
    calls = {"count": 0}

    def fake_popen(*args, **kwargs):
        calls["count"] += 1
        return _CompletedProcess(args[0], kwargs)

    engine = OCRConversionEngine(runtime, popen_factory=fake_popen)
    with pytest.raises(ConversionError, match="safe decoding limit"):
        engine.convert(_request(source, tmp_path / "out.txt"))

    assert calls["count"] == 0
    assert not (tmp_path / "out.txt").exists()


def test_ocr_rejects_input_above_configured_byte_limit_before_process_start(tmp_path):
    source = _png(tmp_path / "oversized.png")
    runtime = _runtime(tmp_path)
    calls = {"count": 0}

    def fake_popen(*args, **kwargs):
        calls["count"] += 1
        return _CompletedProcess(args[0], kwargs)

    engine = OCRConversionEngine(
        runtime,
        max_input_bytes=8,
        popen_factory=fake_popen,
    )
    with pytest.raises(ConversionError, match="configured size limit"):
        engine.convert(_request(source, tmp_path / "out.txt"))

    assert calls["count"] == 0
    assert not (tmp_path / "out.txt").exists()



def test_ocr_workspace_cleanup_failure_is_logged_without_false_failure(
    tmp_path, monkeypatch, caplog
):
    source = _png(tmp_path / "source.png")
    output = tmp_path / "recognized.txt"
    workspace = tmp_path / "iuc-ocr-retained"

    class LockedTemporaryDirectory:
        def __init__(self, *, prefix):
            self.name = str(workspace)
            workspace.mkdir()

        def cleanup(self):
            raise PermissionError("simulated locked OCR workspace")

    monkeypatch.setattr(
        ocr_conversion.tempfile,
        "TemporaryDirectory",
        LockedTemporaryDirectory,
    )
    engine = OCRConversionEngine(
        _runtime(tmp_path),
        popen_factory=lambda args, kwargs=None, **extra: _CompletedProcess(
            args,
            kwargs or extra,
            text="OCR cleanup diagnostic",
        ),
    )

    with caplog.at_level(logging.ERROR, logger="infinity_converter"):
        result = engine.convert(_request(source, output))

    assert output.read_text(encoding="utf-8") == "OCR cleanup diagnostic"
    assert result.bytes_written == output.stat().st_size
    assert "OCR temporary workspace cleanup failed" in caplog.text
    assert "iuc-ocr-retained" in caplog.text
    assert (workspace / "source.png").is_file()
    shutil.rmtree(workspace)
