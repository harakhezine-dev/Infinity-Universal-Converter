"""Tests for the Qt LGPL notices exposed in the desktop application."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication, QPlainTextEdit, QTabWidget

from app.ui.license_dialog import LicenseDialog


def _application():
    return QApplication.instance() or QApplication([])


def test_license_dialog_shows_application_qt_and_third_party_notices(tmp_path):
    _application()
    (tmp_path / "Application").mkdir()
    (tmp_path / "Qt").mkdir()
    (tmp_path / "Application" / "PROPRIETARY-LICENSE.txt").write_text(
        "IUC PROPRIETARY TEST LICENSE", encoding="utf-8"
    )
    (tmp_path / "Qt" / "LGPL-3.0-only.txt").write_text(
        "GNU LESSER GENERAL PUBLIC LICENSE Version 3", encoding="utf-8"
    )
    (tmp_path / "Qt" / "README.md").write_text(
        "Selected LGPL-3.0-only option", encoding="utf-8"
    )
    (tmp_path / "Qt" / "SOURCE-OFFER.txt").write_text(
        "Corresponding source offer", encoding="utf-8"
    )
    (tmp_path / "THIRD_PARTY_NOTICES.md").write_text(
        "Pillow and PDFium notices", encoding="utf-8"
    )

    dialog = LicenseDialog(license_root=tmp_path)
    tabs = dialog.findChild(QTabWidget)

    assert tabs is not None
    assert tabs.count() == 3
    assert tabs.tabText(0) == "Application License"
    assert tabs.tabText(1) == "Qt / PySide6 LGPLv3"
    assert tabs.tabText(2) == "Third-party Notices"

    application_page = tabs.widget(0)
    qt_page = tabs.widget(1)
    third_party_page = tabs.widget(2)
    assert isinstance(application_page, QPlainTextEdit)
    assert isinstance(qt_page, QPlainTextEdit)
    assert isinstance(third_party_page, QPlainTextEdit)
    assert "IUC PROPRIETARY" in application_page.toPlainText()
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in qt_page.toPlainText()
    assert "Corresponding source offer" in qt_page.toPlainText()
    assert "Pillow and PDFium notices" in third_party_page.toPlainText()
    assert application_page.isReadOnly()
    assert qt_page.isReadOnly()
    assert third_party_page.isReadOnly()
    dialog.close()


def test_license_dialog_reports_missing_notice_files(tmp_path):
    _application()
    dialog = LicenseDialog(license_root=tmp_path)
    tabs = dialog.findChild(QTabWidget)

    assert tabs is not None
    assert "not available" in tabs.widget(0).toPlainText()
    assert "not available" in tabs.widget(1).toPlainText()
    assert "not available" in tabs.widget(2).toPlainText()
    dialog.close()
