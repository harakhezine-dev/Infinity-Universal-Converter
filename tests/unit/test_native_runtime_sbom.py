"""Tests for native binary SBOM generation."""

from __future__ import annotations

import hashlib
import json

import pytest

from scripts.create_native_runtime_sbom import create_native_sbom


def _entry(path, payload):
    return {
        "path": path,
        "size_bytes": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
    }


def test_native_sbom_hashes_each_native_file_and_keeps_license_mapping_pending(tmp_path):
    runtime = tmp_path / "IUC"
    runtime.mkdir()
    qt = runtime / "Qt6Core.dll"
    qt.write_bytes(b"Qt Core test DLL")
    app = runtime / "IUC.exe"
    app.write_bytes(b"application PE test bytes")
    qt_rel = "Qt6Core.dll"
    app_rel = "IUC.exe"
    manifest = {
        "schema_version": 1,
        "product": "Infinity Universal Converter",
        "version": "3.0.0",
        "architecture": "windows-x64",
        "source_commit": "a" * 40,
        "files": [_entry(qt_rel, qt.read_bytes()), _entry(app_rel, app.read_bytes())],
        "native_files": [qt_rel, app_rel],
    }
    manifest_path = tmp_path / "runtime-manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    sbom_path = tmp_path / "native.cdx.json"
    review_path = tmp_path / "native-license-review.csv"
    result = create_native_sbom(manifest_path, runtime, sbom_path, review_path)

    bom = json.loads(sbom_path.read_text(encoding="utf-8"))
    assert result["native_file_count"] == 2
    assert result["license_mapping_verified"] is False
    assert result["redistribution_cleared"] is False
    assert bom["metadata"]["component"]["properties"][1]["value"] == "false"
    assert len(bom["components"]) == 2
    qt_component = next(item for item in bom["components"] if item["name"] == qt_rel)
    assert qt_component["hashes"][0]["content"] == hashlib.sha256(qt.read_bytes()).hexdigest()
    assert any(
        item["name"] == "iuc:licenseReviewStatus"
        and item["value"] == "module-specific-review-required"
        for item in qt_component["properties"]
    )
    assert "manual-review-required" in review_path.read_text(encoding="utf-8")


def test_native_sbom_fails_when_a_binary_differs_from_the_runtime_manifest(tmp_path):
    runtime = tmp_path / "IUC"
    runtime.mkdir()
    binary = runtime / "Qt6Core.dll"
    binary.write_bytes(b"modified bytes")
    manifest = {
        "architecture": "windows-x64",
        "files": [_entry("Qt6Core.dll", b"original bytes")],
        "native_files": ["Qt6Core.dll"],
    }
    manifest_path = tmp_path / "runtime.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(RuntimeError, match="does not match its manifest"):
        create_native_sbom(
            manifest_path,
            runtime,
            tmp_path / "native.cdx.json",
            tmp_path / "review.csv",
        )
