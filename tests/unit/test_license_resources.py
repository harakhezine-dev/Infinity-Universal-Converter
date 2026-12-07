"""Tests that pinned redistribution notices are present and unchanged."""
from __future__ import annotations

from pathlib import Path

from scripts.prepare_windows_package import (
    QT_LICENSE_FILES,
    QT_LICENSE_SOURCE_COMMIT,
    ROOT,
    _git_blob_sha256,
)


def test_qt_alternative_license_texts_match_pinned_spdx_blobs():
    assert QT_LICENSE_SOURCE_COMMIT == "cc4fe1ac462bd3ad3c81a07234baf7d9541ee871"
    for filename, expected_blob in QT_LICENSE_FILES.items():
        payload = (ROOT / "licenses" / "Qt" / filename).read_bytes()
        assert _git_blob_sha256(payload) == expected_blob


def test_qt_license_notice_explicitly_keeps_license_choice_unselected():
    notice = (ROOT / "licenses" / "Qt" / "README.md").read_text(encoding="utf-8")
    assert "No Qt license option has been selected" in notice
    assert "or authorize redistribution" in notice


def test_pyidaungsu_test_fonts_include_the_ofl_and_attribution_notice():
    font_dir = ROOT / "tests" / "assets" / "ocr" / "fonts"
    license_text = (font_dir / "OFL-1.1.txt").read_text(encoding="utf-8")
    notice = (font_dir / "NOTICE.md").read_text(encoding="utf-8")
    assert "SIL OPEN FONT LICENSE" in license_text
    assert "Pyidaungsu 2.5.3 Numbers" in notice
    assert "not copied into the installed application's runtime" in notice
