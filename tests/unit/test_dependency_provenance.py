"""Tests for per-build Python artifact hash provenance."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.create_dependency_provenance import build_provenance


def test_build_provenance_records_external_wheel_hashes_and_local_source_commit(tmp_path):
    report = {
        "install": [
            {
                "metadata": {"name": "PySide6-Essentials", "version": "6.12.1"},
                "download_info": {
                    "url": "https://pypi.org/packages/pyside.whl?token=secret",
                    "archive_info": {"hashes": {"sha256": "a" * 64}},
                },
            },
            {
                "metadata": {"name": "infinity-universal-converter", "version": "3.0.0"},
                "download_info": {"url": "file:///workspace/project"},
                "is_direct": True,
            },
        ]
    }
    report_path = tmp_path / "pip-report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    lock = tmp_path / "requirements-hashed.lock"
    sbom = tmp_path / "dependencies.cdx.json"
    provenance_path = tmp_path / "provenance.json"

    result = build_provenance(
        report_path,
        lock,
        sbom,
        provenance_path,
        source_commit="a" * 40,
    )

    assert result["hashed_external_distributions"] == 1
    assert "pyside6-essentials==6.12.1 --hash=sha256:" + ("a" * 64) in lock.read_text()
    bom = json.loads(sbom.read_text())
    assert bom["components"][0]["hashes"][0]["content"] == "a" * 64
    url = bom["components"][0]["properties"][1]["value"]
    assert url == "https://pypi.org/packages/pyside.whl"
    assert "secret" not in sbom.read_text()
    provenance = json.loads(provenance_path.read_text())
    assert provenance["source_commit"] == "a" * 40
    assert provenance["local_source_distributions"][0]["source_commit"] == "a" * 40


def test_build_provenance_fails_when_external_artifact_has_no_sha256(tmp_path):
    report = {
        "install": [
            {
                "metadata": {"name": "UnsafePackage", "version": "1.0"},
                "download_info": {"url": "https://example.invalid/unsafe.whl"},
            }
        ]
    }
    report_path = tmp_path / "pip-report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(RuntimeError, match="No SHA-256"):
        build_provenance(
            report_path,
            tmp_path / "lock",
            tmp_path / "sbom",
            tmp_path / "provenance",
            source_commit="b" * 40,
        )


def test_build_provenance_accepts_sha256_git_object_id(tmp_path):
    source_commit = "e" * 64
    report = {
        "install": [
            {
                "metadata": {"name": "WheelPackage", "version": "1.0"},
                "download_info": {
                    "url": "https://pypi.org/packages/wheel.whl",
                    "archive_info": {"hashes": {"sha256": "c" * 64}},
                },
            }
        ]
    }
    report_path = tmp_path / "pip-report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")

    result = build_provenance(
        report_path,
        tmp_path / "lock",
        tmp_path / "sbom",
        tmp_path / "provenance",
        source_commit=source_commit,
    )

    assert result["source_commit"] == source_commit


def test_build_provenance_rejects_invalid_source_sha(tmp_path):
    report_path = tmp_path / "pip-report.json"
    report_path.write_text(json.dumps({"install": []}), encoding="utf-8")

    with pytest.raises(ValueError, match="40- or 64-character"):
        build_provenance(
            report_path,
            tmp_path / "lock",
            tmp_path / "sbom",
            tmp_path / "provenance",
            source_commit="not-a-sha",
        )
