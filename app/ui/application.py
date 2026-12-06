"""Desktop application composition and lifecycle."""

from __future__ import annotations

import logging
import sys
from PySide6.QtGui import QIcon
from collections.abc import Sequence

from PySide6.QtWidgets import QApplication

from app.core.logging_config import configure_logging
from app.core.settings import AppSettings, SettingsStore
from app.core.identity import (
    APP_DISPLAY_NAME,
    APP_ORGANIZATION_NAME,
    APP_SHORT_NAME,
    APP_ICON_PATH,
)
from app.ui.main_window import MainWindow


def create_application(argv: Sequence[str] | None = None) -> QApplication:
    """Create or reuse the Qt application object."""
    application = QApplication.instance()
    if application is None:
        application = QApplication(list(argv) if argv is not None else sys.argv)
    application.setApplicationName(APP_SHORT_NAME)
    application.setApplicationDisplayName(APP_DISPLAY_NAME)
    application.setOrganizationName(APP_ORGANIZATION_NAME)
    if APP_ICON_PATH.is_file():
        application.setWindowIcon(QIcon(str(APP_ICON_PATH)))
    return application


def run(argv: Sequence[str] | None = None) -> int:
    """Load preferences and run the desktop event loop."""
    logger = configure_logging()
    store = SettingsStore()
    try:
        settings = store.load()
    except Exception:
        logger.exception("Settings could not be loaded; using safe defaults")
        settings = AppSettings()

    application = create_application(argv)
    window = MainWindow(settings)

    def save_settings() -> None:
        try:
            store.save(settings)
        except Exception:
            logging.getLogger("infinity_converter").exception(
                "Settings could not be saved"
            )

    application.aboutToQuit.connect(save_settings)
    window.show()
    logger.info("Application started")
    return application.exec()
