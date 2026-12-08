"""Tests for the Qt/PySide native-binary inventory."""

from __future__ import annotations

import pytest

from scripts.collect_qt_runtime_inventory import collect_inventory


def _runtime(root):
    (root / "PySide6" / "Qt" / "plugins" / "platforms").mkdir(parents=True)
    (root / "shiboken6").mkdir()
    (root / "PySide6" / "Qt" / "QtCore.pyd").write_bytes(b"pyside core extension")
    (root / "shiboken6" / "Shiboken.pyd").write_bytes(b"shiboken extension")
    (root / "Qt6Core.dll").write_bytes(b"qt core dll")
    (root / "PySide6" / "Qt" / "plugins" / "platforms" / "qwindows.dll").write_bytes(
        b"windows platform plugin"
    )
    return root


def test_inventory_lists_qt_shared_libraries_bindings_and_plugins(tmp_path):
    inventory = collect_inventory(_runtime(tmp_path / "IUC"))

    assert inventory["file_count"] == 4
    assert inventory["categories"]["qt_shared_library"] == 1
    assert inventory["categories"]["pyside_extension"] == 1
    assert inventory["categories"]["shiboken_extension"] == 1
    assert inventory["categories"]["qt_plugin_candidate"] == 1
    assert inventory["license_mapping_verified"] is False
    assert inventory["gpl_only_module_presence"] == (
        "not_detected_by_known_qt_6_12_gpl_dll_denylist"
    )
    assert inventory["detected_gpl_only_modules"] == []
    assert inventory["redistribution_cleared"] is False
    assert all(
        len(item["sha256"]) == 64
        and item["license_mapping"] == "requires_release_specific_review"
        for item in inventory["files"]
    )


def test_inventory_detects_a_known_gpl_only_qt_module(tmp_path):
    root = tmp_path / "IUC"
    root.mkdir()
    (root / "Qt6Core.dll").write_bytes(b"qt core")
    (root / "Qt6Quick3D.dll").write_bytes(b"GPL only Qt module")

    inventory = collect_inventory(root)

    assert inventory["gpl_only_module_presence"] == "detected"
    assert inventory["detected_gpl_only_modules"] == ["Qt6Quick3D.dll"]


def test_inventory_does_not_misclassify_regular_lgpl_qt_core(tmp_path):
    root = tmp_path / "IUC"
    root.mkdir()
    (root / "Qt6Core.dll").write_bytes(b"qt core")
    (root / "Qt6Widgets.dll").write_bytes(b"qt widgets")

    inventory = collect_inventory(root)

    assert inventory["gpl_only_module_presence"] == (
        "not_detected_by_known_qt_6_12_gpl_dll_denylist"
    )
    assert inventory["detected_gpl_only_modules"] == []


def test_inventory_fails_when_no_qt_runtime_files_are_found(tmp_path):
    (tmp_path / "IUC").mkdir()

    with pytest.raises(RuntimeError, match="No Qt, PySide or Shiboken"):
        collect_inventory(tmp_path / "IUC")


def test_inventory_rejects_symlinked_qt_native_file(tmp_path):
    root = tmp_path / "IUC"
    root.mkdir()
    outside = tmp_path / "Qt6Core.dll"
    outside.write_bytes(b"qt core")
    try:
        (root / "Qt6Core.dll").symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation is not available on this runner")

    with pytest.raises(RuntimeError, match="not a regular"):
        collect_inventory(root)
