"""Desktop application composition and lifecycle."""

from __future__ import annotations

import logging
import sys
from PySide6.QtGui import QIcon
from collections.abc import Sequence

from PySide6.QtWidgets import QApplication

from app.core.logging_config import configure_logging
from app.core.paths import get_app_data_dir
from app.jobs import JobManager, SQLiteJobRepository
from app.core.settings import AppSettings, SettingsStore
from app.core.identity import (
    APP_DISPLAY_NAME,
    APP_ORGANIZATION_NAME,
    APP_SHORT_NAME,
    APP_ICON_PATH,
)
from app.ui.main_window import MainWindow
from app.ui.fonts import load_bundled_fonts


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
    try:
        load_bundled_fonts(application)
    except Exception:
        application.setProperty(
            "iucBundledFontLoadError",
            "The packaged Pyidaungsu font set could not be loaded.",
        )
        logging.getLogger("infinity_converter").exception(
            "The bundled Pyidaungsu font family could not be loaded; "
            "Myanmar glyph rendering may be incomplete"
        )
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
    try:
        history_repository = SQLiteJobRepository(
            get_app_data_dir() / "job-history.sqlite3",
            max_history_entries=settings.job_history_limit,
            history_retention_days=settings.job_history_retention_days,
        )
        job_manager = JobManager(repository=history_repository)
        history_warning = None
    except Exception:
        logger.exception(
            "Persistent job history is unavailable; using session-only history"
        )
        job_manager = JobManager()
        history_warning = (
            "Persistent job history is unavailable. Conversion will continue "
            "with session-only history; check the application log."
        )

    window = MainWindow(settings, job_manager=job_manager)
    if history_warning:
        window.statusBar().showMessage(history_warning, 15000)
    font_warning = application.property("iucBundledFontLoadError")
    if font_warning:
        window.statusBar().showMessage(
            f"{font_warning} Repair or reinstall IUC to restore its bundled Myanmar fonts.",
            20000,
        )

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
