"""Tests for keyboard-first workspace navigation and command palette."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QGraphicsOpacityEffect

from app.ui.command_palette import CommandPalette, PaletteCommand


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
    dialog = CommandPalette(commands)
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
        (PaletteCommand("Open PDF", "Open PDF tools", "Ctrl+2", lambda: None),)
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
        for index in range(5):
            sequence = f"Ctrl+{index + 1}"
            assert sequence in window._workspace_shortcuts
            assert window._workspace_shortcuts[sequence].key().toString() == sequence
            assert sequence in window.tab_widget.tabToolTip(index)
        window._workspace_shortcuts["Ctrl+3"].activated.emit()
        assert window.tab_widget.currentIndex() == 2
    finally:
        for animation in window._tab_animations.values():
            animation.stop()
        window.close()


def test_tab_transition_uses_short_interruptible_opacity_animation(qapp, tmp_path):
    from app.core.settings import AppSettings
    from app.ui.main_window import MainWindow

    window = MainWindow(AppSettings(language="en", output_directory=str(tmp_path)))
    try:
        window.tab_widget.setCurrentIndex(3)
        effect = window._tab_opacity_effects[3]
        animation = window._tab_animations[3]
        assert isinstance(effect, QGraphicsOpacityEffect)
        assert animation.duration() == 160
        assert animation.endValue() == 1.0
        animation.stop()
    finally:
        for animation in window._tab_animations.values():
            animation.stop()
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
        for animation in window._tab_animations.values():
            animation.stop()
        window.close()
