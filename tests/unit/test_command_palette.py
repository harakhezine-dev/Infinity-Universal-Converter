"""Tests for keyboard-first workspace navigation and command palette."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QDialog

from app.ui.command_palette import CommandPalette, PaletteCommand
from app.ui.theme import AnimatedTabWidget


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_command_palette_filters_commands_and_accepts_the_selected_action(qapp):
    called = []
    commands = (
        PaletteCommand("Open PDF Tools", "Render and organize PDFs", "Ctrl+2",
                       lambda: called.append("pdf"), "Navigate"),
        PaletteCommand("Refresh history", "Reload local jobs", "F5",
                       lambda: called.append("history"), "History"),
    )
    dialog = CommandPalette(commands, language="en")
    try:
        dialog.search_edit.setText("history")
        assert dialog.result_count_label.text() == "1 command"
        assert dialog.command_list.currentItem().text().startswith("Refresh history")
        dialog.search_edit.returnPressed.emit()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.selected_command is commands[1]
        assert called == []
        dialog.selected_command.callback()
        assert called == ["history"]
    finally:
        dialog.close()


def test_command_palette_empty_search_results_are_safe(qapp):
    dialog = CommandPalette(
        (PaletteCommand("Open PDF", "Open PDF tools", "Ctrl+2", lambda: None),),
        language="en",
    )
    try:
        dialog.search_edit.setText("no matching command")
        assert dialog.result_count_label.text() == "0 commands"
        assert dialog.command_list.currentItem() is None
        dialog.search_edit.returnPressed.emit()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog.selected_command is None
    finally:
        dialog.close()


def test_main_window_exposes_keyboard_navigation_and_accessible_tabs(qapp, tmp_path):
    from app.core.settings import AppSettings
    from app.ui.main_window import MainWindow

    window = MainWindow(AppSettings(language="en", output_directory=str(tmp_path)))
    try:
        assert window.tab_widget.accessibleName() == "Infinity Universal Converter workspace"
        assert window.tab_widget.tabBar().isMovable() is False
        assert isinstance(window.tab_widget, AnimatedTabWidget)
        for index in range(5):
            sequence = f"Ctrl+{index + 1}"
            assert sequence in window._workspace_shortcuts
            assert window._workspace_shortcuts[sequence].key().toString() == sequence
            assert sequence in window.tab_widget.tabToolTip(index)
        window._workspace_shortcuts["Ctrl+3"].activated.emit()
        assert window.tab_widget.currentIndex() == 2
    finally:
        window.close()


def test_main_window_tab_animation_respects_reduced_motion(qapp, tmp_path):
    from app.core.settings import AppSettings
    from app.ui.main_window import MainWindow

    window = MainWindow(AppSettings(language="en", output_directory=str(tmp_path)))
    try:
        assert isinstance(window.tab_widget, AnimatedTabWidget)
        window.tab_widget.setProperty("reduceMotion", True)
        window.tab_widget.setCurrentIndex(3)
        assert window.tab_widget._page_animation is None
        assert window.tab_widget.widget(3).graphicsEffect() is None
    finally:
        window.close()


def test_keyboard_shortcuts_route_add_start_and_cancel_to_current_page(qapp, tmp_path, monkeypatch):
    from app.core.settings import AppSettings
    from app.ui.main_window import MainWindow

    window = MainWindow(AppSettings(language="en", output_directory=str(tmp_path)))
    called = []
    try:
        monkeypatch.setattr(
            window.ocr_tools_panel, "_choose_files",
            lambda: called.append("choose"),
        )
        monkeypatch.setattr(
            window.ocr_tools_panel, "_start",
            lambda: called.append("start"),
        )
        monkeypatch.setattr(
            window.ocr_tools_panel, "cancel_active_jobs",
            lambda: called.append("cancel"),
        )
        window.tab_widget.setCurrentIndex(3)
        window._workspace_shortcuts["Ctrl+O"].activated.emit()
        window._workspace_shortcuts["Ctrl+Enter"].activated.emit()
        window._workspace_shortcuts["Ctrl+Shift+X"].activated.emit()
        assert called == ["choose", "start", "cancel"]
    finally:
        window.close()


def test_command_palette_arrow_keys_move_between_visible_results(qapp):
    commands = (
        PaletteCommand("Open Image", "Image converter", "Ctrl+1", lambda: None),
        PaletteCommand("Open PDF", "PDF tools", "Ctrl+2", lambda: None),
        PaletteCommand("Open OCR", "OCR tools", "Ctrl+4", lambda: None),
    )
    dialog = CommandPalette(commands, language="en")
    try:
        assert dialog.command_list.currentRow() == 0
        dialog._move_selection(1)
        assert dialog.command_list.currentItem().text().startswith("Open PDF")
        dialog.search_edit.setText("ocr")
        assert dialog.command_list.currentRow() == 2
        dialog._move_selection(-1)
        assert dialog.command_list.currentRow() == 2
    finally:
        dialog.close()


def test_command_palette_uses_myanmar_default_language(qapp):
    command = PaletteCommand("History", "Local jobs", "F5", lambda: None)
    dialog = CommandPalette((command,))
    try:
        assert dialog.search_edit.placeholderText().startswith("လုပ်ဆောင်ချက်")
        assert dialog.result_count_label.text() == "ရလဒ် 1 ခု"
        assert "ရွေးချယ်ရန်" in dialog.keyboard_hint_label.text()
    finally:
        dialog.close()


def test_main_window_reduced_motion_preference_updates_all_motion(qapp, tmp_path):
    from app.core.settings import AppSettings
    from app.ui.main_window import MainWindow

    settings = AppSettings(language="en", output_directory=str(tmp_path))
    window = MainWindow(settings)
    try:
        assert window.reduce_motion_checkbox.isChecked() is False
        window.reduce_motion_checkbox.setChecked(True)
        assert settings.reduce_motion is True
        assert window.tab_widget.property("reduceMotion") is True
        for progress_bar in (
            window.progress_bar,
            window.pdf_tools_panel.progress_bar,
            window.office_tools_panel.progress_bar,
            window.ocr_tools_panel.progress_bar,
        ):
            assert progress_bar.property("reduceMotion") is True
        window.reduce_motion_checkbox.setChecked(False)
        assert settings.reduce_motion is False
        assert window.tab_widget.property("reduceMotion") is False
        for progress_bar in (
            window.progress_bar,
            window.pdf_tools_panel.progress_bar,
            window.office_tools_panel.progress_bar,
            window.ocr_tools_panel.progress_bar,
        ):
            assert progress_bar.property("reduceMotion") is False
    finally:
        window.close()


def test_main_window_restores_reduced_motion_across_all_workspaces(qapp, tmp_path):
    from app.core.settings import AppSettings
    from app.ui.main_window import MainWindow

    settings = AppSettings(
        language="en",
        output_directory=str(tmp_path),
        reduce_motion=True,
    )
    window = MainWindow(settings)
    try:
        assert window.reduce_motion_checkbox.isChecked() is True
        assert window.tab_widget.property("reduceMotion") is True
        for progress_bar in (
            window.progress_bar,
            window.pdf_tools_panel.progress_bar,
            window.office_tools_panel.progress_bar,
            window.ocr_tools_panel.progress_bar,
        ):
            assert progress_bar.property("reduceMotion") is True
    finally:
        window.close()
