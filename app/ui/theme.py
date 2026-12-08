"""Modern light/dark visual system and lightweight UI motion helpers."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsOpacityEffect,
    QProgressBar,
    QTabWidget,
)


def resolve_theme(application: QApplication, theme: str) -> str:
    """Resolve the user's theme preference to a concrete light or dark palette."""
    if theme not in {"system", "light", "dark"}:
        raise ValueError("theme must be system, light or dark")
    if theme != "system":
        return theme
    window = application.palette().color(QPalette.ColorRole.Window)
    return "dark" if window.lightness() < 128 else "light"


def stylesheet_for(theme: str) -> str:
    """Return the application-wide Fluent-inspired Qt stylesheet."""
    if theme == "dark":
        colors = {
            "canvas": "#0B1220",
            "surface": "#121D2F",
            "surface_alt": "#17243A",
            "input": "#0F192A",
            "text": "#E8EEF8",
            "muted": "#9BAAC0",
            "border": "#293850",
            "primary": "#718BFF",
            "primary_hover": "#8EA2FF",
            "primary_text": "#091126",
            "selection": "#25365A",
            "track": "#25334A",
            "table_alt": "#142137",
            "tooltip": "#1C2B43",
        }
    elif theme == "light":
        colors = {
            "canvas": "#F3F6FC",
            "surface": "#FFFFFF",
            "surface_alt": "#F7F9FD",
            "input": "#FBFCFF",
            "text": "#172238",
            "muted": "#65738B",
            "border": "#DCE3EF",
            "primary": "#4263EB",
            "primary_hover": "#3453D1",
            "primary_text": "#FFFFFF",
            "selection": "#E7EDFF",
            "track": "#E5EAF3",
            "table_alt": "#F7F9FD",
            "tooltip": "#172238",
        }
    else:
        raise ValueError("stylesheet theme must be light or dark")

    c = colors
    return f"""
    QWidget {{
        color: {c['text']};
        font-family: "Segoe UI", "Pyidaungsu Numbers", "Pyidaungsu", "Myanmar Text", sans-serif;
        font-size: 10pt;
        outline: none;
    }}
    QMainWindow, QDialog, QStackedWidget {{
        background: {c['canvas']};
    }}
    QWidget#centralWidget, QWidget#appSurface {{
        background: {c['canvas']};
    }}
    QLabel#appTitle {{
        color: {c['text']};
        font-size: 23pt;
        font-weight: 700;
    }}
    QLabel#appSubtitle, QLabel#ocrPrivacyNotice,
    QLabel#officeToolsLimitations, QLabel#historyPrivacyDescription {{
        color: {c['muted']};
    }}
    QLabel#commandPaletteTitle {{
        color: {c['text']};
        font-size: 16pt;
        font-weight: 700;
    }}
    QLabel#commandPaletteCount, QLabel#commandPaletteHints {{
        color: {c['muted']};
        font-size: 9pt;
    }}
    QListWidget#commandPaletteList {{
        min-height: 190px;
    }}
    QLabel#emptyState {{
        color: {c['muted']};
        background: {c['surface_alt']};
        border: 1px dashed {c['border']};
        border-radius: 14px;
        padding: 24px;
    }}
    QTabWidget::pane {{
        background: {c['surface']};
        border: 1px solid {c['border']};
        border-radius: 14px;
        top: -1px;
    }}
    QTabBar::tab {{
        color: {c['muted']};
        background: transparent;
        border: 0;
        border-bottom: 3px solid transparent;
        padding: 12px 18px;
        margin-right: 4px;
        min-height: 22px;
        font-weight: 600;
    }}
    QTabBar::tab:hover {{
        color: {c['text']};
        background: {c['surface_alt']};
        border-top-left-radius: 8px;
        border-top-right-radius: 8px;
    }}
    QTabBar::tab:selected {{
        color: {c['primary']};
        border-bottom: 3px solid {c['primary']};
    }}
    QPushButton {{
        color: {c['text']};
        background: {c['surface_alt']};
        border: 1px solid {c['border']};
        border-radius: 9px;
        padding: 8px 14px;
        min-height: 20px;
        font-weight: 600;
    }}
    QPushButton:hover {{
        background: {c['selection']};
        border-color: {c['primary']};
    }}
    QPushButton:focus, QCheckBox:focus, QRadioButton:focus,
    QTabBar::tab:focus {{
        border: 1px solid {c['primary']};
    }}
    QPushButton:pressed {{
        background: {c['surface']};
        padding-top: 9px;
        padding-bottom: 7px;
    }}
    QPushButton:disabled {{
        color: {c['muted']};
        background: {c['surface_alt']};
        border-color: {c['border']};
    }}
    QPushButton#primaryButton {{
        color: {c['primary_text']};
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
            stop:0 {c['primary']}, stop:1 {c['primary_hover']});
        border: 0;
        border-radius: 10px;
        font-weight: 700;
        padding: 9px 18px;
    }}
    QPushButton#primaryButton:hover {{
        background: {c['primary_hover']};
    }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
        color: {c['text']};
        background: {c['input']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 8px 10px;
        min-height: 20px;
        selection-background-color: {c['selection']};
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus,
    QDoubleSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{
        border: 1px solid {c['primary']};
    }}
    QComboBox::drop-down {{
        border: 0;
        width: 26px;
    }}
    QComboBox QAbstractItemView {{
        color: {c['text']};
        background: {c['surface']};
        border: 1px solid {c['border']};
        selection-background-color: {c['selection']};
        outline: 0;
    }}
    QListWidget, QTableWidget {{
        color: {c['text']};
        background: {c['surface']};
        alternate-background-color: {c['table_alt']};
        border: 1px solid {c['border']};
        border-radius: 11px;
        padding: 5px;
        gridline-color: {c['border']};
        selection-background-color: {c['selection']};
    }}
    QListWidget::item {{
        padding: 9px;
        border-radius: 7px;
    }}
    QListWidget::item:hover {{
        background: {c['surface_alt']};
    }}
    QListWidget::item:selected, QTableWidget::item:selected {{
        color: {c['text']};
        background: {c['selection']};
    }}
    QHeaderView::section {{
        color: {c['muted']};
        background: {c['surface_alt']};
        border: 0;
        border-bottom: 1px solid {c['border']};
        padding: 9px 10px;
        font-weight: 700;
    }}
    QGroupBox {{
        color: {c['text']};
        background: {c['surface']};
        border: 1px solid {c['border']};
        border-radius: 12px;
        margin-top: 12px;
        padding: 14px 12px 10px 12px;
        font-weight: 700;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 6px;
        color: {c['muted']};
    }}
    QCheckBox {{
        spacing: 8px;
        padding: 4px;
    }}
    QCheckBox::indicator {{
        width: 17px;
        height: 17px;
        border: 1px solid {c['border']};
        border-radius: 5px;
        background: {c['input']};
    }}
    QCheckBox::indicator:checked {{
        background: {c['primary']};
        border-color: {c['primary']};
    }}
    QProgressBar {{
        color: {c['text']};
        background: {c['track']};
        border: 0;
        border-radius: 7px;
        min-height: 12px;
        max-height: 12px;
        text-align: center;
    }}
    QProgressBar::chunk {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 {c['primary']}, stop:1 {c['primary_hover']});
        border-radius: 6px;
    }}
    QStatusBar {{
        color: {c['muted']};
        background: {c['surface']};
        border-top: 1px solid {c['border']};
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {c['border']};
        border-radius: 5px;
        min-height: 26px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {c['muted']};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: transparent;
        height: 0;
    }}
    QToolTip {{
        color: {c['text']};
        background: {c['tooltip']};
        border: 1px solid {c['border']};
        padding: 6px 8px;
        border-radius: 6px;
    }}
    QMessageBox {{
        background: {c['surface']};
    }}
    """


def apply_theme(application: QApplication, theme: str) -> str:
    """Apply a resolved palette and return the concrete theme name."""
    resolved = resolve_theme(application, theme)
    application.setStyle("Fusion")
    application.setStyleSheet(stylesheet_for(resolved))
    return resolved


class AnimatedTabWidget(QTabWidget):
    """Tab widget with subtle, interruptible page transitions.

    Set the ``reduceMotion`` dynamic property to True to disable transitions.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._page_animation: QPropertyAnimation | None = None
        self._page_widget = None
        self._page_effect: QGraphicsOpacityEffect | None = None
        self.currentChanged.connect(self._animate_current_page)

    def _clear_page_animation(self) -> None:
        animation = self._page_animation
        widget = self._page_widget
        effect = self._page_effect
        self._page_animation = None
        self._page_widget = None
        self._page_effect = None
        if animation is not None:
            animation.stop()
        if widget is not None and widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)
        if animation is not None:
            animation.deleteLater()

    def set_reduced_motion(self, enabled: bool) -> None:
        """Enable or disable page transitions, cleaning up active motion safely."""
        reduced = bool(enabled)
        self.setProperty("reduceMotion", reduced)
        if reduced:
            self._clear_page_animation()

    def _animate_current_page(self, index: int) -> None:
        self._clear_page_animation()
        if index < 0 or self.property("reduceMotion") is True:
            return
        page = self.widget(index)
        if page is None or page.graphicsEffect() is not None:
            return

        effect = QGraphicsOpacityEffect(page)
        effect.setOpacity(0.92)
        page.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(150)
        animation.setStartValue(0.92)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.finished.connect(self._finish_page_animation)
        self._page_widget = page
        self._page_effect = effect
        self._page_animation = animation
        animation.start()

    def _finish_page_animation(self) -> None:
        animation = self._page_animation
        widget = self._page_widget
        effect = self._page_effect
        self._page_animation = None
        self._page_widget = None
        self._page_effect = None
        if widget is not None and widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)
        if animation is not None:
            animation.deleteLater()


class AnimatedProgressBar(QProgressBar):
    """Progress bar with a short, interruptible easing animation."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._value_animation = QPropertyAnimation(self, b"value", self)
        self._value_animation.setDuration(240)
        self._value_animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def set_reduced_motion(self, enabled: bool) -> None:
        """Disable progress interpolation when reduced motion is requested."""
        reduced = bool(enabled)
        self.setProperty("reduceMotion", reduced)
        if reduced:
            self._value_animation.stop()

    def set_animated_value(self, value: int) -> None:
        target = max(self.minimum(), min(self.maximum(), int(value)))
        if self.property("reduceMotion") is True:
            self._value_animation.stop()
            self.setValue(target)
            return
        if target == self.value():
            return
        self._value_animation.stop()
        self._value_animation.setStartValue(self.value())
        self._value_animation.setEndValue(target)
        self._value_animation.start()
