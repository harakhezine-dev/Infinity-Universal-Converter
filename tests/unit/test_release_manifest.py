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
    assert result["signing_status"] == "unsigned"
    assert result["signing_required"] is False
    assert result["signing_policy"] == "optional"
    assert "SmartScreen" in result["unsigned_windows_warning"]
    assert result["redistribution_cleared"] is False
    assert result["license_mapping_verified"] is False
    saved = json.loads((tmp_path / "IUC-Release-Manifest.json").read_text())
    assert len(saved["assets"]) == 4


def test_release_manifest_requires_signed_scan_and_external_approval_records(tmp_path):
    import json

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

    signing = tmp_path / "signing.json"
    signing.write_text(json.dumps({"signing_status": "signed-and-verified"}), encoding="utf-8")
    defender = tmp_path / "defender.json"
    defender.write_text(json.dumps({"scan_status": "completed-no-new-detections"}), encoding="utf-8")
    native = tmp_path / "native.json"
    native.write_text(json.dumps({"unresolved_dependency_count": 2}), encoding="utf-8")

    record = "https://example.invalid/review-record"
    result = create_release_manifest(
        tmp_path,
        version="3.0.0",
        source_commit="c" * 40,
        signing_attestation=signing,
        defender_report=defender,
        native_dependency_report=native,
        native_dependency_review_approved=True,
        native_dependency_review_record_url=record,
        legal_review_approved=True,
        legal_review_record_url=record,
        native_license_mapping_verified=True,
        native_license_mapping_record_url=record,
        qt_relink_test_approved=True,
        qt_relink_test_record_url=record,
    )

    assert result["redistribution_cleared"] is True
    assert result["release_state"] == "draft-candidate-pending-owner-publication"
    assert result["native_dependency_review_status"] == "manual-review-approved"
    assert result["unresolved_native_dependency_count"] == 2
    assert result["defender_scan_status"] == "completed-no-new-detections"


def test_release_manifest_rejects_approval_without_https_evidence(tmp_path):
    import json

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

    with pytest.raises(ValueError, match="HTTPS evidence record URL"):
        create_release_manifest(
            tmp_path,
            version="3.0.0",
            source_commit="d" * 40,
            native_license_mapping_verified=True,
            native_license_mapping_record_url="not-a-url",
        )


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



def test_release_manifest_allows_unsigned_candidate_when_all_other_gates_pass(tmp_path):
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

    defender = tmp_path / "defender.json"
    defender.write_text(
        json.dumps({"scan_status": "completed-no-new-detections"}),
        encoding="utf-8",
    )
    native = tmp_path / "native.json"
    native.write_text(
        json.dumps({"unresolved_dependency_count": 0}),
        encoding="utf-8",
    )
    record = "https://example.invalid/review-record"

    result = create_release_manifest(
        tmp_path,
        version="3.0.0",
        source_commit="e" * 40,
        defender_report=defender,
        native_dependency_report=native,
        legal_review_approved=True,
        legal_review_record_url=record,
        native_license_mapping_verified=True,
        native_license_mapping_record_url=record,
        qt_relink_test_approved=True,
        qt_relink_test_record_url=record,
        native_dependency_review_approved=True,
        native_dependency_review_record_url=record,
    )

    assert result["signing_status"] == "unsigned"
    assert result["redistribution_cleared"] is True
    assert result["release_state"] == "draft-candidate-pending-owner-publication"
