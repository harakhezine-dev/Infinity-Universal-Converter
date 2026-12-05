"""Tests for offline file detection."""

import pytest

from app.detection import FileAccessError, FileDetector


@pytest.fixture
def detector():
    return FileDetector()


def test_detect_pdf_signature(tmp_path, detector):
    path = tmp_path / "document.pdf"
    path.write_bytes(b"%PDF-1.7\nexample")

    result = detector.detect(path)

    assert result.format_id == "pdf"
    assert result.signature_format == "pdf"
    assert result.verified_by_signature
    assert not result.mismatch


def test_detect_png_signature(tmp_path, detector):
    path = tmp_path / "image.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)

    result = detector.detect(path)

    assert result.format_id == "png"
    assert result.verified_by_signature


def test_detect_jpeg_signature(tmp_path, detector):
    path = tmp_path / "image.jpg"
    path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 20)

    result = detector.detect(path)

    assert result.format_id == "jpeg"


def test_detect_extension_signature_mismatch(tmp_path, detector):
    path = tmp_path / "fake.pdf"
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)

    result = detector.detect(path)

    assert result.extension_format == "pdf"
    assert result.signature_format == "png"
    assert result.mismatch
    assert not result.verified_by_signature


def test_unknown_file_returns_unknown(tmp_path, detector):
    path = tmp_path / "unknown.xyz"
    path.write_bytes(b"random content")

    result = detector.detect(path)

    assert result.format_id is None
    assert not result.verified_by_signature


def test_known_extension_without_signature_is_unverified(
    tmp_path,
    detector,
):
    path = tmp_path / "document.pdf"
    path.write_bytes(b"not a pdf")

    result = detector.detect(path)

    assert result.format_id == "pdf"
    assert result.signature_format is None
    assert not result.verified_by_signature
    assert not result.mismatch


def test_zip_office_container_is_not_claimed_verified(
    tmp_path,
    detector,
):
    path = tmp_path / "document.docx"
    path.write_bytes(b"PK\x03\x04" + b"\x00" * 20)

    result = detector.detect(path)

    assert result.format_id == "zip"
    assert result.signature_format == "zip"
    assert not result.verified_by_signature
    assert not result.mismatch
    assert result.warnings


def test_detect_ole_container(tmp_path, detector):
    path = tmp_path / "legacy.doc"
    path.write_bytes(
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 20
    )

    result = detector.detect(path)

    assert result.format_id == "ole"
    assert result.verified_by_signature


def test_detect_webp_signature(tmp_path, detector):
    path = tmp_path / "image.webp"
    path.write_bytes(b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 20)

    result = detector.detect(path)

    assert result.format_id == "webp"


def test_detect_rejects_missing_file(tmp_path, detector):
    with pytest.raises(FileAccessError):
        detector.detect(tmp_path / "missing.pdf")


def test_detect_rejects_directory(tmp_path, detector):
    with pytest.raises(FileAccessError):
        detector.detect(tmp_path)


def test_detector_rejects_too_small_signature_buffer():
    with pytest.raises(ValueError):
        FileDetector(signature_bytes=4)


def test_detector_does_not_modify_source(tmp_path, detector):
    path = tmp_path / "document.pdf"
    original = b"%PDF-1.7\noriginal data"
    path.write_bytes(original)

    detector.detect(path)

    assert path.read_bytes() == original

@pytest.mark.parametrize(
    ("extension", "form_type", "expected_format"),
    [
        (".webp", b"WEBP", "webp"),
        (".wav", b"WAVE", "wav"),
    ],
)
def test_riff_based_formats_require_valid_header(
    tmp_path, detector, extension, form_type, expected_format
):
    path = tmp_path / f"valid{extension}"
    path.write_bytes(
        b"RIFF" + b"\x20\x00\x00\x00"
        + form_type + b"\x00" * 20
    )

    result = detector.detect(path)

    assert result.signature_format == expected_format
    assert result.format_id == expected_format
    assert result.verified_by_signature


@pytest.mark.parametrize(
    ("extension", "form_type"),
    [
        (".webp", b"WEBP"),
        (".wav", b"WAVE"),
    ],
)
def test_riff_subtype_without_riff_header_is_not_verified(
    tmp_path, detector, extension, form_type
):
    path = tmp_path / f"invalid{extension}"
    path.write_bytes(
        b"NOPE" + b"\x20\x00\x00\x00"
        + form_type + b"\x00" * 20
    )

    result = detector.detect(path)

    assert result.signature_format is None
    assert not result.verified_by_signature
