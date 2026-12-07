"""Regression tests for the adaptive desktop theme definitions."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from app.ui.theme import stylesheet_for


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
