"""GUI regressions for privacy-aware conversion history controls."""
from __future__ import annotations

import csv
import os
import stat
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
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



def test_history_panel_search_and_status_filter_are_independent(qapp, tmp_path):
    manager = JobManager(InMemoryJobRepository())
    completed = _add_completed_job(manager, tmp_path)
    failed = manager.create_job(
        tmp_path / "failed-source.txt",
        tmp_path / "failed-output.txt",
    )
    manager.start_job(failed.job_id)
    manager.fail_job(failed.job_id, "synthetic failure marker")

    panel = JobHistoryPanel(AppSettings(language="en"), manager)
    try:
        assert panel.table.rowCount() == 2

        panel.search_edit.setText("failed-source")
        assert panel.table.rowCount() == 1
        assert panel.table.item(0, 0).data(Qt.ItemDataRole.UserRole) == failed.job_id

        panel.search_edit.clear()
        failed_index = panel.status_filter.findData(JobStatus.FAILED.value)
        panel.status_filter.setCurrentIndex(failed_index)
        assert panel.table.rowCount() == 1
        assert panel.table.item(0, 0).data(Qt.ItemDataRole.UserRole) == failed.job_id

        panel.status_filter.setCurrentIndex(0)
        assert panel.table.rowCount() == 2
        assert _row_for_job(panel, completed.job_id) >= 0
    finally:
        panel.close()


def test_history_panel_opens_selected_output_and_containing_folder(
    qapp, tmp_path, monkeypatch
):
    manager = JobManager(InMemoryJobRepository())
    job = _add_completed_job(manager, tmp_path)
    output = Path(job.output_path)
    output.write_text("safe output fixture", encoding="utf-8")
    opened_urls = []
    monkeypatch.setattr(
        QDesktopServices,
        "openUrl",
        lambda url: opened_urls.append(url.toLocalFile()) or True,
    )

    panel = JobHistoryPanel(AppSettings(language="en"), manager)
    try:
        panel.table.setCurrentCell(_row_for_job(panel, job.job_id), 0)
        assert panel.open_output_button.isEnabled()
        assert panel.open_folder_button.isEnabled()

        panel.open_output_button.click()
        panel.open_folder_button.click()

        expected_output = QUrl.fromLocalFile(str(output.absolute())).toLocalFile()
        expected_folder = QUrl.fromLocalFile(str(output.parent.absolute())).toLocalFile()
        assert opened_urls == [expected_output, expected_folder]
    finally:
        panel.close()


def test_history_panel_never_enables_open_output_for_symlink(
    qapp, tmp_path
):
    manager = JobManager(InMemoryJobRepository())
    job = _add_completed_job(manager, tmp_path)
    target = tmp_path / "external.txt"
    target.write_text("do not open through history", encoding="utf-8")
    output = Path(job.output_path)
    try:
        output.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is unavailable")

    panel = JobHistoryPanel(AppSettings(language="en"), manager)
    try:
        panel.table.setCurrentCell(_row_for_job(panel, job.job_id), 0)
        assert not panel.open_output_button.isEnabled()
    finally:
        panel.close()


def test_history_panel_saves_age_retention_setting_and_prunes_terminal_records(
    qapp, tmp_path
):
    from dataclasses import replace
    from datetime import datetime, timedelta, timezone

    repository = InMemoryJobRepository()
    manager = JobManager(repository)
    old = _add_completed_job(manager, tmp_path)
    old_time = datetime.now(timezone.utc) - timedelta(days=90)
    repository.update(
        replace(
            manager.get_job(old.job_id),
            created_at=old_time,
            started_at=old_time + timedelta(seconds=1),
            finished_at=old_time + timedelta(seconds=2),
        )
    )
    settings = AppSettings(language="en")
    panel = JobHistoryPanel(settings, manager)
    try:
        panel.retention_days_spin.setValue(30)
        panel.save_retention_days_button.click()

        assert settings.job_history_retention_days == 30
        with pytest.raises(JobNotFoundError):
            manager.get_job(old.job_id)
        assert panel.status_label.text() == panel._labels["saved_days"]

        panel.retention_days_spin.setValue(0)
        panel.save_retention_days_button.click()
        assert settings.job_history_retention_days == 0
    finally:
        panel.close()



def test_history_panel_rejects_output_under_symlinked_parent(
    qapp, tmp_path
):
    from dataclasses import replace

    real_folder = tmp_path / "real-output"
    real_folder.mkdir()
    linked_folder = tmp_path / "linked-output"
    try:
        linked_folder.symlink_to(real_folder, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory symlink creation is unavailable")

    manager = JobManager(InMemoryJobRepository())
    job = _add_completed_job(manager, tmp_path)
    output = linked_folder / "result.md"
    (real_folder / "result.md").write_text("do not open through a linked parent", encoding="utf-8")
    manager._repository.update(
        replace(manager.get_job(job.job_id), output_path=output)
    )

    panel = JobHistoryPanel(AppSettings(language="en"), manager)
    try:
        panel.table.setCurrentCell(_row_for_job(panel, job.job_id), 0)
        assert not panel.open_output_button.isEnabled()
        assert not panel.open_folder_button.isEnabled()
    finally:
        panel.close()
