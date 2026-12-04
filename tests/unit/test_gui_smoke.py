import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

from app.core.settings import AppSettings
from app.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_main_window_uses_myanmar_default_and_has_file_picker(qapp):
    window = MainWindow(AppSettings())
    try:
        assert window.windowTitle() == "Infinity Universal Converter"
        assert window.add_files_button.text() == "ဖိုင်များရွေးရန်"
        assert window.file_list.count() == 0
        assert not window.empty_label.isHidden()
    finally:
        window.close()
