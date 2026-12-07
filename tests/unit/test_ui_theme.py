"""Regression tests for the adaptive desktop theme definitions."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QAbstractAnimation
from PySide6.QtWidgets import QApplication, QWidget

from app.ui.theme import AnimatedProgressBar, AnimatedTabWidget, stylesheet_for


@pytest.mark.parametrize(
    ("theme", "expected_background", "expected_primary"),
    [
        ("light", "#F3F6FC", "#4263EB"),
        ("dark", "#0B1220", "#718BFF"),
    ],
)
def test_theme_stylesheet_contains_consistent_palette_tokens(
    theme: str,
    expected_background: str,
    expected_primary: str,
):
    stylesheet = stylesheet_for(theme)
    assert expected_background in stylesheet
    assert expected_primary in stylesheet
    assert "QTabBar::tab:selected" in stylesheet
    assert "QProgressBar::chunk" in stylesheet
    assert "QPushButton#primaryButton" in stylesheet


def test_stylesheet_rejects_unresolved_system_theme():
    with pytest.raises(ValueError, match="light or dark"):
        stylesheet_for("system")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_animated_tabs_fade_and_clean_up_when_navigation_is_interrupted(qapp):
    tabs = AnimatedTabWidget()
    tabs.addTab(QWidget(), "Images")
    tabs.addTab(QWidget(), "PDF")
    try:
        tabs.setCurrentIndex(1)
        first_animation = tabs._page_animation
        assert first_animation is not None
        assert first_animation.endValue() == 1.0
        assert tabs.widget(1).graphicsEffect() is not None

        tabs.setCurrentIndex(0)
        assert tabs.widget(1).graphicsEffect() is None
        assert tabs._page_animation is not None
        assert tabs.widget(0).graphicsEffect() is not None

        tabs._page_animation.stop()
        tabs._finish_page_animation()
        assert tabs.widget(0).graphicsEffect() is None
        assert tabs._page_animation is None
    finally:
        tabs.close()


def test_animated_tabs_respect_reduced_motion_setting(qapp):
    tabs = AnimatedTabWidget()
    tabs.setProperty("reduceMotion", True)
    tabs.addTab(QWidget(), "Images")
    tabs.addTab(QWidget(), "PDF")
    try:
        tabs.setCurrentIndex(1)
        assert tabs._page_animation is None
        assert tabs.widget(1).graphicsEffect() is None
    finally:
        tabs.close()


def test_reduced_motion_can_interrupt_an_active_page_transition(qapp):
    tabs = AnimatedTabWidget()
    tabs.addTab(QWidget(), "Images")
    tabs.addTab(QWidget(), "PDF")
    try:
        tabs.setCurrentIndex(1)
        assert tabs._page_animation is not None
        tabs.set_reduced_motion(True)
        assert tabs._page_animation is None
        assert tabs.widget(1).graphicsEffect() is None
        tabs.setCurrentIndex(0)
        assert tabs._page_animation is None
    finally:
        tabs.close()


def test_progress_animation_is_disabled_when_reduced_motion_is_enabled(qapp):
    progress = AnimatedProgressBar()
    progress.setRange(0, 100)
    progress.setValue(10)
    try:
        progress.set_reduced_motion(True)
        progress.set_animated_value(75)
        assert progress.value() == 75
        assert progress._value_animation.state() == QAbstractAnimation.State.Stopped
    finally:
        progress.close()
