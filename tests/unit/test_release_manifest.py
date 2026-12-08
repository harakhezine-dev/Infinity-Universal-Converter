"""Tests for release commit and artifact integrity manifest generation."""

from __future__ import annotations

import hashlib
import json

import pytest

from scripts.create_release_manifest import create_release_manifest


def test_release_manifest_binds_four_assets_to_commit_and_checksums(tmp_path):
    names = (
        "IUC-Setup-3.0.0.exe",
        "IUC-Portable-3.0.0.zip",
        "IUC-Source-3.0.0.zip",
        "IUC-Qt-LGPLv3-Corresponding-Sources-6.12.1.zip",
    )
    lines = []
    for name in names:
        payload = name.encode("utf-8")
        (tmp_path / name).write_bytes(payload)
        lines.append(f"{hashlib.sha256(payload).hexdigest()}  {name}")
    (tmp_path / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="ascii")

    result = create_release_manifest(
        tmp_path,
        version="3.0.0",
        source_commit="a" * 40,
    )

    assert result["source_commit"] == "a" * 40
    assert result["signing_status"] == "unsigned-validation-build"
    assert result["redistribution_cleared"] is False
    assert result["license_mapping_verified"] is False
    saved = json.loads((tmp_path / "IUC-Release-Manifest.json").read_text())
    assert len(saved["assets"]) == 4


def test_release_manifest_rejects_a_checksum_mismatch(tmp_path):
    for name in (
        "IUC-Setup-3.0.0.exe",
        "IUC-Portable-3.0.0.zip",
        "IUC-Source-3.0.0.zip",
        "IUC-Qt-LGPLv3-Corresponding-Sources-6.12.1.zip",
    ):
        (tmp_path / name).write_bytes(name.encode())
    (tmp_path / "SHA256SUMS.txt").write_text("0" * 64 + "  IUC-Setup-3.0.0.exe\n", encoding="ascii")

    with pytest.raises(RuntimeError, match="does not match"):
        create_release_manifest(tmp_path, version="3.0.0", source_commit="b" * 40)
