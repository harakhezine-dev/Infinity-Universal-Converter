"""Tests for the licensing package prepared for Windows installer builds."""

from __future__ import annotations

import json
from types import SimpleNamespace

from PySide6 import QtCore

from scripts.prepare_licensing_package import prepare_licensing_package


def test_prepare_licensing_package_records_selected_route_and_keeps_clearance_false(
    tmp_path, monkeypatch
):
    root = tmp_path / "source"
    build = tmp_path / "build" / "windows"
    license_dir = build / "third_party_licenses"
    (license_dir / "Qt").mkdir(parents=True)
    (license_dir / "Application").mkdir()
    (license_dir / "Qt" / "LGPL-3.0-only.txt").write_text(
        "LGPL full license", encoding="utf-8"
    )
    (license_dir / "license-audit.json").write_text(
        json.dumps({"redistribution_cleared": False}), encoding="utf-8"
    )
    (license_dir / "THIRD_PARTY_NOTICES.md").write_text(
        "# generated notices\n", encoding="utf-8"
    )
    (root / "licenses" / "Qt").mkdir(parents=True)
    (root / "LICENSE").write_text("Proprietary application license", encoding="utf-8")
    (root / "licenses" / "Qt" / "LGPL-3.0-only.txt").write_text(
        "LGPL full license", encoding="utf-8"
    )
    (root / "licenses" / "Qt" / "README.md").write_text(
        "Qt LGPL selection notice", encoding="utf-8"
    )
    (root / "licenses" / "Qt" / "SOURCE-OFFER.txt").write_text(
        "Qt source offer", encoding="utf-8"
    )

    def fake_distribution(name):
        return SimpleNamespace(
            version="6.12.1",
            metadata={
                "License-Expression": (
                    "LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only"
                )
            },
        )

    monkeypatch.setattr(
        "scripts.prepare_licensing_package.metadata.distribution",
        fake_distribution,
    )
    monkeypatch.setattr(QtCore, "qVersion", lambda: "6.12.1")

    audit = prepare_licensing_package(root=root, build_dir=build)

    assert audit["application_license"] == "Proprietary"
    assert audit["qt_license_mode"] == "LGPL-3.0-only"
    assert audit["qt_runtime_version_verified"] == "6.12.1"
    assert audit["redistribution_cleared"] is False
    assert audit["legal_review_required"] is True
    assert (
        license_dir / "Application" / "PROPRIETARY-LICENSE.txt"
    ).read_text(encoding="utf-8") == "Proprietary application license"
    installer_text = (
        license_dir / "Application" / "INSTALL-LICENSE.txt"
    ).read_text(encoding="utf-8")
    assert "Proprietary application license" in installer_text
    assert "LGPL full license" in installer_text
    assert "Qt source offer" in installer_text
