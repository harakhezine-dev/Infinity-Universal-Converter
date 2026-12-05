"""Initial PySide6 desktop shell (conversion actions are added in later phases)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QListWidget,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.settings import AppSettings
from app.core.identity import APP_DISPLAY_NAME, APP_ICON_PATH, APP_SHORT_NAME

_TRANSLATIONS = {
    "my": {
        "subtitle": "ဖိုင်များကို လုံခြုံစွာ၊ Offline ဖြင့် ပြောင်းလဲရန်",
        "add_files": "ဖိုင်များရွေးရန်",
        "empty": "စတင်ရန် ဖိုင်များကို ရွေးချယ်ပါ",
        "status": "အသင့်ဖြစ်ပါပြီ • Offline",
        "dialog": "ဖိုင်များရွေးချယ်ရန်",
    },
    "en": {
        "subtitle": "Convert your files securely and offline",
        "add_files": "Add files",
        "empty": "Choose files to get started",
        "status": "Ready • Offline",
        "dialog": "Select files",
    },
}


class MainWindow(QMainWindow):
    """Minimal, accessible desktop shell for the conversion workflow."""

    def __init__(self, settings: AppSettings | None = None) -> None:
        super().__init__()
        self.settings = settings or AppSettings()
        labels = _TRANSLATIONS[self.settings.language]

        self.setWindowTitle(APP_SHORT_NAME)
        if APP_ICON_PATH.is_file():
            self.setWindowIcon(QIcon(str(APP_ICON_PATH)))
        self.setMinimumSize(820, 560)

        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(32, 28, 32, 24)
        layout.setSpacing(16)

        self.title_label = QLabel(APP_DISPLAY_NAME)
        self.title_label.setObjectName("appTitle")
        self.title_label.setAccessibleName(APP_DISPLAY_NAME)
        self.title_label.setStyleSheet("font-size: 25px; font-weight: 700;")

        subtitle = QLabel(labels["subtitle"])
        subtitle.setObjectName("appSubtitle")
        subtitle.setStyleSheet("font-size: 14px;")

        self.add_files_button = QPushButton(labels["add_files"])
        self.add_files_button.setMinimumHeight(42)
        self.add_files_button.clicked.connect(self._choose_files)

        self.file_list = QListWidget()
        self.file_list.setAccessibleName("Selected files")
        self.file_list.setMinimumHeight(280)

        self.empty_label = QLabel(labels["empty"])
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setObjectName("emptyState")

        layout.addWidget(self.title_label)
        layout.addWidget(subtitle)
        layout.addSpacing(8)
        layout.addWidget(self.add_files_button)
        layout.addWidget(self.file_list, 1)
        layout.addWidget(self.empty_label)

        self.setCentralWidget(central)
        self.statusBar().showMessage(labels["status"])
        self._update_empty_state()

    def _choose_files(self) -> None:
        labels = _TRANSLATIONS[self.settings.language]
        selected, _ = QFileDialog.getOpenFileNames(self, labels["dialog"])
        for file_name in selected:
            path = Path(file_name)
            existing = {
                self.file_list.item(index).text()
                for index in range(self.file_list.count())
            }
            if str(path) not in existing:
                self.file_list.addItem(str(path))
        self._update_empty_state()

    def _update_empty_state(self) -> None:
        self.empty_label.setVisible(self.file_list.count() == 0)
