"""Tests for packaged deployment smoke-test fixtures."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PIL")
pytest.importorskip("pypdf")

from PIL import Image
from pypdf import PdfReader

from app.diagnostics.package_smoke import _create_two_page_scan_pdf


def test_package_smoke_scan_fixture_is_a_real_two_page_image_pdf(tmp_path):
    image_path = tmp_path / "scan.png"
    output_path = tmp_path / "two-page-scan.pdf"
    with Image.new("RGB", (320, 240), color="white") as image:
        image.save(image_path, format="PNG")

    _create_two_page_scan_pdf(image_path, output_path)

    reader = PdfReader(output_path, strict=True)
    try:
        assert len(reader.pages) == 2
        assert all(float(page.mediabox.width) > 0 for page in reader.pages)
        assert all(float(page.mediabox.height) > 0 for page in reader.pages)
        assert all("/Resources" in page for page in reader.pages)
    finally:
        reader.close()
