"""Local conversion-job history and retention controls."""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.settings import AppSettings
from app.jobs import JobManager
from app.models.contracts import ConversionJob, JobStatus


class JobHistoryPanel(QWidget):
    """Display local job metadata and allow safe cleanup of terminal records."""

    def __init__(
        self,
        settings: AppSettings,
        job_manager: JobManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.job_manager = job_manager
        self._my = settings.language == "my"

        self._labels = {
            "title": "လုပ်ဆောင်မှုမှတ်တမ်း" if self._my else "Conversion history",
            "description": (
                "ဖိုင်အမည်နှင့် လုပ်ဆောင်မှုအခြေအနေများကို ဤစက်တွင်းတွင်သာ သိမ်းဆည်းထားသည်။ "
                "Document အကြောင်းအရာနှင့် PDF Password များကို မသိမ်းပါ။"
                if self._my else
                "Job metadata is stored locally. Document contents and PDF passwords are not stored."
            ),
            "refresh": "ပြန်လည်ဖတ်ရန်" if self._my else "Refresh",
            "clear": "ပြီးဆုံးမှတ်တမ်းများ ရှင်းရန်" if self._my else "Clear finished history",
            "delete": "ရွေးထားသောမှတ်တမ်း ဖျက်ရန်" if self._my else "Delete selected record",
            "export": "CSV ထုတ်ယူရန်" if self._my else "Export CSV",
            "select_record": "ဖျက်ရန် မှတ်တမ်းတစ်ခု ရွေးပါ။" if self._my else "Select a history record first.",
            "delete_title": "မှတ်တမ်းဖျက်ရန်" if self._my else "Delete history record",
            "delete_body": "ရွေးထားသော ပြီးဆုံးမှတ်တမ်းကိုသာ ဖျက်ပါမည်။ Active Job များကို မဖျက်ပါ။ ဆက်လုပ်မလား။" if self._my else "Delete this terminal record? Active jobs cannot be deleted.",
            "deleted": "မှတ်တမ်းကို ဖျက်ပြီးပါပြီ" if self._my else "History record deleted",
            "export_empty": "ထုတ်ယူရန် မှတ်တမ်းမရှိသေးပါ။" if self._my else "There are no history records to export.",
            "export_saved": "CSV မှတ်တမ်းကို သိမ်းဆည်းပြီးပါပြီ" if self._my else "History CSV exported",
            "export_exists": "ရွေးထားသောဖိုင် ရှိပြီးသားဖြစ်သည်။ အခြားအမည်ရွေးပါ။" if self._my else "That file already exists. Choose a new filename.",
            "export_privacy": "Export တွင် local file paths နှင့် error messages ပါဝင်ပြီး document contents သို့မဟုတ် passwords မပါဝင်ပါ။" if self._my else "The export contains local paths and error messages, never document contents or passwords.",
            "retention": "သိမ်းထားမည့် မှတ်တမ်းအရေအတွက်" if self._my else "Retained history records",
            "save": "သိမ်းမည်" if self._my else "Save",
            "status": "အခြေအနေ" if self._my else "Status",
            "input": "မူရင်းဖိုင်" if self._my else "Input file",
            "output": "ရလဒ်ဖိုင်" if self._my else "Output file",
            "created": "စတင်ချိန်" if self._my else "Created",
            "progress": "တိုးတက်မှု" if self._my else "Progress",
            "error": "အမှား" if self._my else "Error",
            "empty": "မှတ်တမ်းမရှိသေးပါ" if self._my else "No conversion history yet",
            "pending": "စောင့်ဆိုင်းနေ" if self._my else "Pending",
            "running": "လုပ်ဆောင်နေ" if self._my else "Running",
            "completed": "ပြီးစီး" if self._my else "Completed",
            "failed": "မအောင်မြင်" if self._my else "Failed",
            "cancelled": "ပယ်ဖျက်ပြီး" if self._my else "Cancelled",
            "confirm_title": "မှတ်တမ်းရှင်းလင်းရန်" if self._my else "Clear history",
            "confirm_body": (
                "ပြီးဆုံးပြီး၊ မအောင်မြင်သော၊ ပယ်ဖျက်ထားသော မှတ်တမ်းများကို ဖျက်မည်။ "
                "လက်ရှိလုပ်ဆောင်နေသော Job များကို မဖျက်ပါ။ ဆက်လုပ်မလား။"
                if self._my else
                "Delete completed, failed and cancelled records? Active jobs will be preserved."
            ),
            "saved": "History retention limit ကို သိမ်းဆည်းပြီးပါပြီ" if self._my else "History retention limit saved",
            "cleared": "ပြီးဆုံးမှတ်တမ်း {count} ခု ရှင်းလင်းပြီးပါပြီ" if self._my else "Cleared {count} finished records",
            "unavailable": "မှတ်တမ်းကို ဖတ်၍မရပါ" if self._my else "History is unavailable",
        }

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(10)

        title = QLabel(self._labels["title"])
        title.setObjectName("historyTitle")
        title.setStyleSheet("font-size: 18px; font-weight: 650;")
        root.addWidget(title)

        description = QLabel(self._labels["description"])
        description.setWordWrap(True)
        description.setObjectName("historyPrivacyDescription")
        root.addWidget(description)

        toolbar = QHBoxLayout()
        self.refresh_button = QPushButton(self._labels["refresh"])
        self.clear_button = QPushButton(self._labels["clear"])
        self.delete_button = QPushButton(self._labels["delete"])
        self.export_button = QPushButton(self._labels["export"])
        toolbar.addWidget(self.refresh_button)
        toolbar.addWidget(self.clear_button)
        toolbar.addWidget(self.delete_button)
        toolbar.addWidget(self.export_button)
        toolbar.addStretch(1)
        root.addLayout(toolbar)

        retention_row = QHBoxLayout()
        self.retention_label = QLabel(self._labels["retention"])
        self.retention_spin = QSpinBox()
        self.retention_spin.setRange(100, 10000)
        self.retention_spin.setSingleStep(100)
        self.retention_spin.setValue(settings.job_history_limit)
        self.retention_spin.setSuffix(" records")
        self.save_retention_button = QPushButton(self._labels["save"])
        retention_row.addWidget(self.retention_label)
        retention_row.addWidget(self.retention_spin)
        retention_row.addWidget(self.save_retention_button)
        retention_row.addStretch(1)
        root.addLayout(retention_row)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels([
            self._labels["status"],
            self._labels["input"],
            self._labels["output"],
            self._labels["created"],
            self._labels["progress"],
            self._labels["error"],
        ])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        root.addWidget(self.table, 1)

        self.status_label = QLabel()
        self.status_label.setObjectName("historyStatus")
        root.addWidget(self.status_label)

        self.refresh_button.clicked.connect(self.refresh)
        self.clear_button.clicked.connect(self._clear_finished)
        self.delete_button.clicked.connect(self._delete_selected)
        self.export_button.clicked.connect(self._export_csv)
        self.save_retention_button.clicked.connect(self._save_retention)
        self.refresh()

    def _status_label(self, status: JobStatus) -> str:
        return {
            JobStatus.PENDING: self._labels["pending"],
            JobStatus.RUNNING: self._labels["running"],
            JobStatus.COMPLETED: self._labels["completed"],
            JobStatus.FAILED: self._labels["failed"],
            JobStatus.CANCELLED: self._labels["cancelled"],
        }[status]

    @staticmethod
    def _created_text(job: ConversionJob) -> str:
        return job.created_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")

    def _item(self, text: str, tooltip: str = "") -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setToolTip(tooltip or text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        return item

    def refresh(self) -> None:
        try:
            jobs = self.job_manager.list_jobs()
        except Exception as exc:
            self.table.setRowCount(0)
            self.status_label.setText(f"{self._labels['unavailable']}: {exc}")
            return

        self.table.setRowCount(len(jobs))
        for row, job in enumerate(jobs):
            input_path = str(job.input_path)
            output_path = str(job.output_path)
            error = job.error_message or ""
            values = (
                (self._status_label(job.status), job.status.value),
                (Path(job.input_path).name, input_path),
                (Path(job.output_path).name, output_path),
                (self._created_text(job), job.created_at.isoformat()),
                (f"{job.progress.percentage:.0f}%", job.progress.message),
                (error[:250], error),
            )
            for column, (display, tooltip) in enumerate(values):
                item = self._item(display, tooltip)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, job.job_id)
                self.table.setItem(row, column, item)
        self.status_label.setText(
            self._labels["empty"] if not jobs else f"{len(jobs)} records"
        )

    def _clear_finished(self) -> None:
        answer = QMessageBox.question(
            self,
            self._labels["confirm_title"],
            self._labels["confirm_body"],
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            deleted = self.job_manager.clear_terminal_history()
        except Exception as exc:
            self.status_label.setText(f"{self._labels['unavailable']}: {exc}")
            return
        self.refresh()
        self.status_label.setText(self._labels["cleared"].format(count=deleted))

    def _delete_selected(self) -> None:
        row = self.table.currentRow()
        status_item = self.table.item(row, 0) if row >= 0 else None
        job_id = (
            status_item.data(Qt.ItemDataRole.UserRole)
            if status_item is not None
            else None
        )
        if not isinstance(job_id, str) or not job_id:
            self.status_label.setText(self._labels["select_record"])
            return

        answer = QMessageBox.question(
            self,
            self._labels["delete_title"],
            self._labels["delete_body"],
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            self.job_manager.delete_terminal_job(job_id)
        except Exception as exc:
            self.status_label.setText(f"{self._labels['unavailable']}: {exc}")
            return

        self.refresh()
        self.status_label.setText(self._labels["deleted"])

    def _export_csv(self) -> None:
        try:
            jobs = self.job_manager.list_jobs()
        except Exception as exc:
            self.status_label.setText(f"{self._labels['unavailable']}: {exc}")
            return
        if not jobs:
            self.status_label.setText(self._labels["export_empty"])
            return

        self.status_label.setText(self._labels["export_privacy"])
        filename, _ = QFileDialog.getSaveFileName(
            self,
            self._labels["export"],
            "IUC-history.csv",
            "CSV files (*.csv)",
        )
        if not filename:
            return

        target = Path(filename)
        if target.suffix.lower() != ".csv":
            target = target.with_suffix(".csv")

        headers = (
            "job_id",
            "status",
            "input_path",
            "additional_input_paths",
            "output_path",
            "created_at",
            "started_at",
            "finished_at",
            "progress_percentage",
            "progress_message",
            "error_message",
        )
        descriptor: int | None = None
        created = False
        cleanup_created_file = False
        try:
            descriptor = os.open(
                target,
                os.O_WRONLY
                | os.O_CREAT
                | os.O_EXCL
                | getattr(os, "O_BINARY", 0)
                | getattr(os, "O_NOFOLLOW", 0),
                0o600,
            )
            created = True
            with os.fdopen(
                descriptor,
                "w",
                encoding="utf-8-sig",
                newline="",
            ) as stream:
                descriptor = None
                writer = csv.DictWriter(stream, fieldnames=headers)
                writer.writeheader()
                for job in jobs:
                    writer.writerow({
                        "job_id": job.job_id,
                        "status": job.status.value,
                        "input_path": str(job.input_path),
                        "additional_input_paths": json.dumps(
                            [str(path) for path in job.additional_input_paths],
                            ensure_ascii=False,
                        ),
                        "output_path": str(job.output_path),
                        "created_at": job.created_at.isoformat(),
                        "started_at": (
                            job.started_at.isoformat() if job.started_at else ""
                        ),
                        "finished_at": (
                            job.finished_at.isoformat() if job.finished_at else ""
                        ),
                        "progress_percentage": job.progress.percentage,
                        "progress_message": job.progress.message,
                        "error_message": job.error_message or "",
                    })
                stream.flush()
                os.fsync(stream.fileno())
        except FileExistsError:
            self.status_label.setText(self._labels["export_exists"])
            return
        except (OSError, csv.Error, ValueError) as exc:
            cleanup_created_file = created
            self.status_label.setText(
                f"{self._labels['unavailable']}: {exc}"
            )
            return
        finally:
            if descriptor is not None:
                os.close(descriptor)
            if cleanup_created_file:
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    pass

        self.status_label.setText(
            f"{self._labels['export_saved']}: {target.name}"
        )

    def _save_retention(self) -> None:
        new_limit = self.retention_spin.value()
        try:
            self.job_manager.set_history_limit(new_limit)
        except Exception as exc:
            self.status_label.setText(f"{self._labels['unavailable']}: {exc}")
            return
        self.settings.job_history_limit = new_limit
        self.refresh()
        self.status_label.setText(self._labels["saved"])
