"""Regression tests for application-bundled Pyidaungsu font loading."""
from __future__ import annotations

import json
import os
import shutil

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QApplication

import app.ui.fonts as font_runtime
from app.ui.fonts import BUNDLED_FONT_FILES, load_bundled_fonts
from scripts.prepare_windows_package import PYIDAUNGSU_FONTS, ROOT


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_qt_loads_all_three_pinned_pyidaungsu_font_faces(qapp):
    families = load_bundled_fonts(qapp)

    assert families == {
        "regular": "Pyidaungsu",
        "bold": "Pyidaungsu",
        "numbers": "Pyidaungsu Numbers",
    }
    assert qapp.property("iucBundledFontsLoaded") is True
    assert qapp.property("iucBundledFontFamilies") == (
        "regular=Pyidaungsu;bold=Pyidaungsu;numbers=Pyidaungsu Numbers"
    )
    myanmar_metrics = QFontMetrics(QFont("Pyidaungsu", 12))
    number_metrics = QFontMetrics(QFont("Pyidaungsu Numbers", 12))
    assert myanmar_metrics.horizontalAdvance("မြန်မာစာ") > 0
    assert number_metrics.horizontalAdvance("၀၁၂၃၄၅၆၇၈၉") > 0


def _create_runtime_font_fixture(tmp_path):
    runtime = tmp_path / "fonts"
    runtime.mkdir()
    source_root = ROOT / "tests" / "assets" / "ocr" / "fonts"
    records = []
    for filename, details in PYIDAUNGSU_FONTS.items():
        shutil.copyfile(source_root / filename, runtime / filename)
        records.append(
            {
                "file": filename,
                "family": details["family"],
                "style": details["style"],
                "size_bytes": (runtime / filename).stat().st_size,
                "sha256": details["sha256"],
                "git_blob_sha1": details["git_blob_sha1"],
            }
        )
    (runtime / "runtime-font-manifest.json").write_text(
        json.dumps(
            {
                "runtime": "pyidaungsu-fonts",
                "version": "2.5.3",
                "architecture": "all",
                "license": "OFL-1.1",
                "system_installation": False,
                "fonts": records,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return runtime


def test_runtime_manifest_accepts_exact_pinned_font_file_set(tmp_path):
    runtime = _create_runtime_font_fixture(tmp_path)

    font_runtime._verify_runtime_font_manifest(runtime)

    assert {
        path.name for path in runtime.iterdir()
    } == {
        "runtime-font-manifest.json",
        *(entry[0] for entry in BUNDLED_FONT_FILES.values()),
    }


def test_runtime_manifest_rejects_unexpected_runtime_files(tmp_path):
    runtime = _create_runtime_font_fixture(tmp_path)
    (runtime / "unapproved.ttf").write_bytes(b"unexpected")

    with pytest.raises(RuntimeError, match="unexpected files"):
        font_runtime._verify_runtime_font_manifest(runtime)


def test_runtime_font_integrity_detects_modified_font_bytes(tmp_path):
    runtime = _create_runtime_font_fixture(tmp_path)
    filename, expected_sha256, _family = BUNDLED_FONT_FILES["regular"]
    font_path = runtime / filename
    font_path.write_bytes(b"tampered-font-data")

    actual_sha256 = font_runtime._sha256_regular_file(font_path)

    assert actual_sha256 != expected_sha256
