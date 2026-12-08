"""Tests that pinned redistribution notices are present and unchanged."""
from __future__ import annotations

from pathlib import Path

from scripts.prepare_windows_package import (
    QT_LICENSE_FILES,
    QT_LICENSE_SOURCE_COMMIT,
    ROOT,
    _git_blob_sha256,
    prepare_runtime_fonts,
)


def test_qt_alternative_license_texts_match_pinned_spdx_blobs():
    assert QT_LICENSE_SOURCE_COMMIT == "cc4fe1ac462bd3ad3c81a07234baf7d9541ee871"
    for filename, expected_blob in QT_LICENSE_FILES.items():
        payload = (ROOT / "licenses" / "Qt" / filename).read_bytes()
        assert _git_blob_sha256(payload) == expected_blob


def test_qt_license_notice_selects_lgplv3_without_claiming_clearance():
    notice = (ROOT / "licenses" / "Qt" / "README.md").read_text(encoding="utf-8")
    assert "LGPL-3.0-only option selected" in notice
    assert "redistribution is not yet legally cleared" in notice
    assert "GPL-only Qt modules" in notice


def test_windows_packager_copies_only_selected_qt_lgpl_text(tmp_path, monkeypatch):
    import scripts.prepare_windows_package as packager

    target = tmp_path / "licenses"
    monkeypatch.setattr(packager, "LICENSE_DIR", target)

    copied = packager.collect_qt_license_texts()

    assert "Qt/LGPL-3.0-only.txt" in copied
    assert "Qt/README.md" in copied
    assert not (target / "Qt" / "GPL-2.0-only.txt").exists()
    assert not (target / "Qt" / "GPL-3.0-only.txt").exists()


def test_pyidaungsu_test_fonts_include_the_ofl_and_attribution_notice():
    font_dir = ROOT / "tests" / "assets" / "ocr" / "fonts"
    license_text = (font_dir / "OFL-1.1.txt").read_text(encoding="utf-8")
    notice = (font_dir / "NOTICE.md").read_text(encoding="utf-8")
    assert "SIL OPEN FONT LICENSE" in license_text
    assert "Pyidaungsu 2.5.3 Numbers" in notice
    assert "bundled unchanged in the Windows application runtime" in notice
    assert "does not add" in notice
    assert "Windows system font directory or registry" in notice


def test_windows_packager_copies_all_pinned_fonts_and_ofl_notices(tmp_path, monkeypatch):
    import json

    import scripts.prepare_windows_package as packager

    build_dir = tmp_path / "build" / "windows"
    license_dir = build_dir / "third_party_licenses"
    license_dir.mkdir(parents=True)
    (license_dir / "THIRD_PARTY_NOTICES.md").write_text(
        "# Third-party runtime notices\n", encoding="utf-8"
    )
    (license_dir / "license-audit.json").write_text(
        json.dumps({"redistribution_cleared": False}), encoding="utf-8"
    )
    monkeypatch.setattr(packager, "BUILD_DIR", build_dir)
    monkeypatch.setattr(packager, "LICENSE_DIR", license_dir)

    manifest = prepare_runtime_fonts()

    runtime_dir = build_dir / "runtime-fonts"
    assert manifest["runtime"] == "pyidaungsu-fonts"
    assert len(manifest["fonts"]) == 3
    assert {entry["file"] for entry in manifest["fonts"]} == set(packager.PYIDAUNGSU_FONTS)
    for filename in packager.PYIDAUNGSU_FONTS:
        assert (runtime_dir / filename).read_bytes() == (
            ROOT / "tests" / "assets" / "ocr" / "fonts" / filename
        ).read_bytes()
    assert (runtime_dir / "runtime-font-manifest.json").is_file()
    assert (license_dir / "Pyidaungsu" / "OFL-1.1.txt").is_file()
    assert (license_dir / "Pyidaungsu" / "FONT-NOTICES.md").is_file()
    audit = json.loads((license_dir / "license-audit.json").read_text(encoding="utf-8"))
    assert audit["redistribution_cleared"] is False
    assert audit["additional_runtime_assets"][0]["license"] == "OFL-1.1"
    assert "Pyidaungsu 2.5.3" in (license_dir / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
