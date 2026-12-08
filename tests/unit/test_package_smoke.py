"""Tests for packaged deployment smoke-test fixtures."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PIL")
pytest.importorskip("pypdf")

from PIL import Image
from pypdf import PdfReader

from app.diagnostics.package_smoke import (
    _create_two_page_scan_pdf,
    _validate_package_smoke_environment,
)


def test_package_smoke_scan_fixture_is_a_real_two_page_image_pdf(tmp_path):
    image_path = tmp_path / "scan.png"
    second_image_path = tmp_path / "scan-second.png"
    output_path = tmp_path / "two-page-scan.pdf"
    with Image.new("RGB", (320, 240), color="white") as image:
        image.save(image_path, format="PNG")
    with Image.new("RGB", (240, 320), color="black") as image:
        image.save(second_image_path, format="PNG")

    _create_two_page_scan_pdf(image_path, output_path, second_image_path)

    reader = PdfReader(output_path, strict=True)
    try:
        assert len(reader.pages) == 2
        page_sizes = [
            (float(page.mediabox.width), float(page.mediabox.height))
            for page in reader.pages
        ]
        assert page_sizes[0][0] > page_sizes[0][1]
        assert page_sizes[1][1] > page_sizes[1][0]
        assert all("/Resources" in page for page in reader.pages)
    finally:
        reader.close()


def test_package_smoke_environment_reports_non_isolated_local_run(monkeypatch):
    monkeypatch.delenv("IUC_EXPECT_EMPTY_PATH", raising=False)
    monkeypatch.delenv("IUC_EMPTY_PATH_VERIFIED", raising=False)
    monkeypatch.delenv("IUC_NETWORK_ISOLATION", raising=False)
    monkeypatch.setenv("PATH", "test-path")
    report = _validate_package_smoke_environment()
    assert report["path_empty_at_launch"] is False
    assert report["path_empty_after_bootloader"] is False
    assert report["network_isolation"] == "not-enforced"


def test_package_smoke_accepts_harness_verified_empty_path_after_bootloader_mutation(
    monkeypatch,
):
    monkeypatch.setenv("PATH", "C:/IUC/_internal")
    monkeypatch.setenv("IUC_EXPECT_EMPTY_PATH", "1")
    monkeypatch.setenv("IUC_EMPTY_PATH_VERIFIED", "1")
    monkeypatch.setenv(
        "IUC_NETWORK_ISOLATION",
        "windows-firewall-outbound-block",
    )

    report = _validate_package_smoke_environment()

    assert report["path_empty_at_launch"] is True
    assert report["path_empty_after_bootloader"] is False
    assert report["network_isolation"] == "windows-firewall-outbound-block"


def test_package_smoke_rejects_missing_harness_path_attestation(monkeypatch):
    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("IUC_EXPECT_EMPTY_PATH", "1")
    monkeypatch.delenv("IUC_EMPTY_PATH_VERIFIED", raising=False)
    monkeypatch.setenv(
        "IUC_NETWORK_ISOLATION",
        "windows-firewall-outbound-block",
    )
    with pytest.raises(RuntimeError, match="harness to verify"):
        _validate_package_smoke_environment()


def test_package_smoke_rejects_missing_network_isolation(monkeypatch):
    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("IUC_EXPECT_EMPTY_PATH", "1")
    monkeypatch.setenv("IUC_EMPTY_PATH_VERIFIED", "1")
    monkeypatch.delenv("IUC_NETWORK_ISOLATION", raising=False)
    with pytest.raises(RuntimeError, match="firewall"):
        _validate_package_smoke_environment()
