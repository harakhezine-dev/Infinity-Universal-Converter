"""Tests for the installed frozen-runtime SHA-256 inventory."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from scripts.runtime_manifest import (
    MANIFEST_NAME,
    create_manifest,
    verify_manifest,
)


@pytest.fixture(autouse=True)
def _provide_runtime_source_commit(monkeypatch):
    monkeypatch.setenv("IUC_SOURCE_COMMIT", "a" * 40)


def _runtime_tree(root, *, pyinstaller_internal=False):
    (root / "native").mkdir(parents=True)
    license_parent = root / "_internal" if pyinstaller_internal else root
    license_root = license_parent / "_licenses"
    license_root.mkdir(parents=True)
    (root / "native" / "IUC.exe").write_bytes(b"exe payload")
    (root / "native" / "Qt6Core.dll").write_bytes(b"native payload")
    (license_root / "NOTICE.txt").write_text("third-party notice", encoding="utf-8")
    return root


def test_runtime_manifest_inventories_native_files_and_licenses(tmp_path, monkeypatch):
    root = _runtime_tree(tmp_path / "IUC")
    source_commit = "0123456789abcdef0123456789abcdef01234567"
    monkeypatch.setenv("IUC_SOURCE_COMMIT", source_commit)

    manifest_path = create_manifest(root)
    manifest = verify_manifest(root)

    assert manifest_path.name == MANIFEST_NAME
    assert manifest["architecture"] == "windows-x64"
    assert manifest["source_commit"] == source_commit
    assert manifest["file_count"] == 3
    assert manifest["native_file_count"] == 2
    assert set(manifest["native_files"]) == {
        "native/IUC.exe",
        "native/Qt6Core.dll",
    }
    assert manifest["license_notice_files"] == ["_licenses/NOTICE.txt"]


def test_runtime_manifest_prefers_build_source_commit_over_github_sha(tmp_path, monkeypatch):
    root = _runtime_tree(tmp_path / "IUC")
    source_commit = "abcdef0123456789abcdef0123456789abcdef01"
    monkeypatch.setenv("IUC_SOURCE_COMMIT", source_commit)
    monkeypatch.setenv("GITHUB_SHA", "0" * 40)

    created = create_manifest(root)
    saved = json.loads(created.read_text(encoding="utf-8"))
    assert saved["source_commit"] == source_commit


def test_runtime_manifest_uses_git_head_when_environment_values_are_invalid(monkeypatch):
    from scripts.runtime_manifest import _source_commit

    expected_commit = "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210"
    monkeypatch.setenv("IUC_SOURCE_COMMIT", "local")
    monkeypatch.setenv("GITHUB_SHA", "0123456789abcdef")
    monkeypatch.setattr(
        "scripts.runtime_manifest.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(stdout=expected_commit + "\n"),
    )

    assert _source_commit() == expected_commit


def test_runtime_manifest_accepts_sha256_git_object_id(tmp_path, monkeypatch):
    root = _runtime_tree(tmp_path / "IUC")
    source_commit = "f" * 64
    monkeypatch.setenv("IUC_SOURCE_COMMIT", source_commit)

    manifest = create_manifest(root)
    saved = json.loads(manifest.read_text(encoding="utf-8"))

    assert saved["source_commit"] == source_commit


def test_runtime_manifest_inventories_pyinstaller_v6_internal_licenses(tmp_path):
    root = _runtime_tree(tmp_path / "IUC", pyinstaller_internal=True)

    manifest_path = create_manifest(root)
    manifest = verify_manifest(root)

    assert manifest_path.name == MANIFEST_NAME
    assert manifest["license_notice_files"] == [
        "_internal/_licenses/NOTICE.txt"
    ]


def test_runtime_manifest_rejects_modified_native_binary(tmp_path):
    root = _runtime_tree(tmp_path / "IUC")
    create_manifest(root)
    (root / "native" / "Qt6Core.dll").write_bytes(b"modified native payload")

    with pytest.raises(RuntimeError, match="integrity check failed"):
        verify_manifest(root)


def test_runtime_manifest_rejects_unexpected_installed_file(tmp_path):
    root = _runtime_tree(tmp_path / "IUC")
    create_manifest(root)
    (root / "native" / "unexpected.dll").write_bytes(b"not in manifest")

    with pytest.raises(RuntimeError, match="file set differs"):
        verify_manifest(root)


def test_runtime_manifest_rejects_unsafe_manifest_path(tmp_path):
    root = _runtime_tree(tmp_path / "IUC")
    manifest_path = create_manifest(root)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"][0]["path"] = "../escape.exe"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(RuntimeError, match="unsafe or duplicate"):
        verify_manifest(root)


def test_runtime_manifest_rejects_root_symlink(tmp_path):
    root = _runtime_tree(tmp_path / "IUC")
    link = tmp_path / "IUC-link"
    try:
        link.symlink_to(root, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation is unavailable")
    with pytest.raises(RuntimeError, match="real directory"):
        create_manifest(link)


def test_runtime_manifest_allows_the_nsis_generated_uninstaller_only(tmp_path):
    root = _runtime_tree(tmp_path / "IUC")
    create_manifest(root)
    (root / "Uninstall.exe").write_bytes(b"nsis generated uninstaller")

    manifest = verify_manifest(root)

    assert manifest["installer_generated_exclusions"] == ["Uninstall.exe"]
    assert manifest["file_count"] == 3
