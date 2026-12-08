"""Read-only user interface for application and third-party license notices."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QTabWidget,
    QVBoxLayout,
)


class LicenseDialog(QDialog):
    """Display the proprietary application terms and bundled third-party notices."""

    def __init__(
        self,
        parent=None,
        *,
        license_root: Path | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Open Source Licenses and Notices")
        self.resize(900, 680)

        self._license_root = Path(license_root) if license_root is not None else self._find_license_root()
        tabs = QTabWidget(self)

        application_text = self._read_first(
            (
                self._license_root / "Application" / "PROPRIETARY-LICENSE.txt",
                self._license_root / "LICENSE",
            )
        )
        qt_text = self._read_first(
            (
                self._license_root / "Qt" / "LGPL-3.0-only.txt",
                self._license_root / "licenses" / "Qt" / "LGPL-3.0-only.txt",
            )
        )
        qt_readme = self._read_first(
            (
                self._license_root / "Qt" / "README.md",
                self._license_root / "licenses" / "Qt" / "README.md",
            )
        )
        source_offer = self._read_first(
            (
                self._license_root / "Qt" / "SOURCE-OFFER.txt",
                self._license_root / "licenses" / "Qt" / "SOURCE-OFFER.txt",
            )
        )
        third_party = self._read_first(
            (
                self._license_root / "THIRD_PARTY_NOTICES.md",
                self._license_root / "docs" / "third-party-notices.md",
            )
        )

        tabs.addTab(
            self._text_page(application_text),
            "Application License",
        )
        tabs.addTab(
            self._text_page(
                "\n\n".join(
                    part for part in (qt_readme, qt_text, source_offer) if part
                )
            ),
            "Qt / PySide6 LGPLv3",
        )
        tabs.addTab(
            self._text_page(third_party),
            "Third-party Notices",
        )

        notice = QLabel(
            "Qt / PySide6 is used under the LGPLv3 option. "
            "You retain the rights granted by each third-party license."
        )
        notice.setWordWrap(True)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)

        layout = QVBoxLayout(self)
        layout.addWidget(notice)
        layout.addWidget(tabs, 1)
        layout.addWidget(buttons)

    @staticmethod
    def _find_license_root() -> Path:
        frozen_root = getattr(sys, "_MEIPASS", None)
        if frozen_root:
            return Path(frozen_root) / "_licenses"

        repository_root = Path(__file__).resolve().parents[2]
        packaged_notices = repository_root / "build" / "windows" / "third_party_licenses"
        if packaged_notices.is_dir():
            return packaged_notices
        return repository_root

    @staticmethod
    def _read_first(paths: tuple[Path, ...]) -> str:
        for path in paths:
            try:
                if path.is_file() and not path.is_symlink():
                    return path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
        return "The requested license or notice file is not available in this build."

    @staticmethod
    def _text_page(value: str) -> QPlainTextEdit:
        editor = QPlainTextEdit()
        editor.setReadOnly(True)
        editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        editor.setPlainText(value)
        return editor
