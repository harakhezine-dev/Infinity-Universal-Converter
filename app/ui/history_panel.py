"""Local conversion-job history and retention controls."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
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
        toolbar.addWidget(self.refresh_button)
        toolbar.addWidget(self.clear_button)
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
                self.table.setItem(row, column, self._item(display, tooltip))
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
        if answer is not QMessageBox.StandardButton.Yes:
            return
        try:
            deleted = self.job_manager.clear_terminal_history()
        except Exception as exc:
            self.status_label.setText(f"{self._labels['unavailable']}: {exc}")
            return
        self.refresh()
        self.status_label.setText(self._labels["cleared"].format(count=deleted))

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
