"""GUI regressions for privacy-aware conversion history controls."""
from __future__ import annotations

import csv
import os
import stat
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from app.core.settings import AppSettings
from app.jobs import (
    InMemoryJobRepository,
    JobManager,
    JobNotFoundError,
)
from app.models.contracts import JobStatus
from app.ui.history_panel import JobHistoryPanel


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _add_completed_job(manager: JobManager, tmp_path: Path, *, options=None):
    job = manager.create_job(
        tmp_path / "source.txt",
        tmp_path / "result.md",
        options=options,
    )
    manager.start_job(job.job_id)
    manager.complete_job(job.job_id)
    return job


def _row_for_job(panel: JobHistoryPanel, job_id: str) -> int:
    for row in range(panel.table.rowCount()):
        item = panel.table.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole) == job_id:
            return row
    raise AssertionError(f"Job was not displayed in history: {job_id}")


def test_history_panel_deletes_selected_terminal_record_and_keeps_active_job(
    qapp, tmp_path, monkeypatch
):
    manager = JobManager(InMemoryJobRepository())
    terminal = _add_completed_job(manager, tmp_path)
    active = manager.create_job(
        tmp_path / "active.txt",
        tmp_path / "active-output.md",
    )
    panel = JobHistoryPanel(AppSettings(language="en"), manager)
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )
    try:
        panel.table.setCurrentCell(_row_for_job(panel, terminal.job_id), 0)
        panel.delete_button.click()

        with pytest.raises(JobNotFoundError):
            manager.get_job(terminal.job_id)
        assert manager.get_job(active.job_id).status is JobStatus.PENDING
        assert panel.table.rowCount() == 1
    finally:
        panel.close()


def test_history_panel_exports_metadata_without_conversion_secrets(
    qapp, tmp_path, monkeypatch
):
    manager = JobManager(InMemoryJobRepository())
    secret = "private-conversion-secret"
    job = _add_completed_job(
        manager,
        tmp_path,
        options={"password": secret, "quality": 90},
    )
    target = tmp_path / "history.csv"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(target), "CSV files (*.csv)"),
    )
    panel = JobHistoryPanel(AppSettings(language="en"), manager)
    try:
        panel.export_button.click()

        assert target.is_file()
        with target.open("r", encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == 1
        assert rows[0]["job_id"] == job.job_id
        assert rows[0]["status"] == "completed"
        assert rows[0]["input_path"] == str(job.input_path)
        assert secret not in target.read_text(encoding="utf-8-sig")
        assert "quality" not in target.read_text(encoding="utf-8-sig")
        assert "document contents" not in target.read_text(encoding="utf-8-sig")
        if os.name != "nt":
            assert stat.S_IMODE(target.stat().st_mode) == 0o600
    finally:
        panel.close()


def test_history_csv_export_never_overwrites_existing_file(
    qapp, tmp_path, monkeypatch
):
    manager = JobManager(InMemoryJobRepository())
    _add_completed_job(manager, tmp_path)
    target = tmp_path / "existing.csv"
    original = "preserve-existing-export"
    target.write_text(original, encoding="utf-8")
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(target), "CSV files (*.csv)"),
    )
    panel = JobHistoryPanel(AppSettings(language="en"), manager)
    try:
        panel.export_button.click()
        assert target.read_text(encoding="utf-8") == original
        assert panel.status_label.text() == panel._labels["export_exists"]
    finally:
        panel.close()
