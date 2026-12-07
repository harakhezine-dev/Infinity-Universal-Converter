"""Offline Office document text-extraction workflow."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.settings import AppSettings
from app.core.limits import MAX_BATCH_FILES
from app.jobs import JobManager
from app.models.contracts import ConversionJob
from app.services.conversion_service import ConversionService
from app.workers import ConversionBatchWorker
from app.ui.theme import AnimatedProgressBar

_OFFICE_EXTENSIONS = {".docx", ".xlsx", ".pptx"}
_FORMATS = {
    ".docx": (("Plain text (.txt)", "txt"), ("Markdown (.md)", "md")),
    ".pptx": (("Plain text (.txt)", "txt"), ("Markdown (.md)", "md")),
    ".xlsx": (
        ("CSV — one worksheet (.csv)", "csv"),
        ("Tab-separated text (.txt)", "txt"),
        ("Markdown table (.md)", "md"),
        ("All worksheets — CSV files in ZIP (.zip)", "zip"),
    ),
}


class OfficeToolsPanel(QWidget):
    """Queue and run bounded DOCX/XLSX/PPTX structural text extraction."""

    def __init__(
        self,
        settings: AppSettings,
        job_manager: JobManager,
        conversion_service: ConversionService,
        thread_pool: QThreadPool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.job_manager = job_manager
        self.conversion_service = conversion_service
        self.thread_pool = thread_pool
        self._my = settings.language == "my"
        self._active_worker: ConversionBatchWorker | None = None
        self._active_jobs: list[str] = []
        self._job_items: dict[str, QListWidgetItem] = {}
        self.setAcceptDrops(True)
        self._labels = {
            "subtitle": "Office စာရွက်စာတမ်းများမှ Text ကို Offline ထုတ်ယူရန်" if self._my else "Extract document text offline from Office Open XML files",
            "add": "ဖိုင်များထည့်ရန်" if self._my else "Add files",
            "remove": "ရွေးထားသည်ကို ဖယ်ရှားရန်" if self._my else "Remove selected",
            "clear": "Queue ရှင်းရန်" if self._my else "Clear queue",
            "output": "သိမ်းဆည်းမည့် Folder" if self._my else "Output folder",
            "browse": "ရွေးချယ်ရန်" if self._my else "Browse",
            "format": "Output format" if self._my else "Output format",
            "sheet": "Worksheet အမည် (optional)" if self._my else "Worksheet name (optional)",
            "start": "စတင်မည်" if self._my else "Start extraction",
            "cancel": "ပယ်ဖျက်ရန်" if self._my else "Cancel",
            "empty": "DOCX, XLSX သို့မဟုတ် PPTX ဖိုင်များထည့်ပါ" if self._my else "Add DOCX, XLSX or PPTX files",
            "ready": "အသင့်ဖြစ်ပါပြီ • Offline" if self._my else "Ready • Offline",
            "started": "Office text extraction စတင်ပါပြီ…" if self._my else "Office extraction started…",
            "processing": "လုပ်ဆောင်နေသည်" if self._my else "Processing",
            "failed": "မအောင်မြင်ပါ" if self._my else "Failed",
            "cancelled": "ပယ်ဖျက်ပြီး" if self._my else "Cancelled",
            "cancelling": "ပယ်ဖျက်ရန် တောင်းဆိုထားသည်…" if self._my else "Cancellation requested…",
            "done": "လုပ်ဆောင်မှု ပြီးဆုံးပါပြီ" if self._my else "Batch finished",
            "processed": "လုပ်ဆောင်ပြီး" if self._my else "processed",
            "dialog_files": "Office ဖိုင်များရွေးချယ်ရန်" if self._my else "Select Office files",
            "dialog_folder": "Output Folder ရွေးချယ်ရန်" if self._my else "Select output folder",
            "no_files": "လုပ်ဆောင်ရန် Office ဖိုင်များထည့်ပါ။" if self._my else "Add Office files before starting.",
            "same_type": "Batch တစ်ခုတွင် DOCX/XLSX/PPTX အမျိုးအစားတူဖိုင်များသာ ထည့်ပါ။" if self._my else "A batch must contain only one Office format (DOCX, XLSX or PPTX).",
            "too_many": "ဖိုင် ၅၁ ဖိုင်ထက် မကျော်ရပါ။" if self._my else "A batch may contain at most 51 files.",
            "folder_error": "Output Folder ကို အသုံးပြု၍မရပါ" if self._my else "The output folder is unavailable",
            "limits": "Text-only extraction ဖြစ်သည်။ Layout, images, charts, macros, animations နှင့် formulas များကို မထိန်းသိမ်းပါ။" if self._my else "Text-only extraction. Layout, images, charts, macros, animations and formula recalculation are not preserved.",
        }

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(10)
        subtitle = QLabel(self._labels["subtitle"])
        subtitle.setObjectName("officeToolsSubtitle")
        root.addWidget(subtitle)
        limitation = QLabel(self._labels["limits"])
        limitation.setWordWrap(True)
        limitation.setObjectName("officeToolsLimitations")
        root.addWidget(limitation)

        actions = QHBoxLayout()
        self.add_files_button = QPushButton(self._labels["add"])
        self.remove_button = QPushButton(self._labels["remove"])
        self.clear_button = QPushButton(self._labels["clear"])
        for button in (self.add_files_button, self.remove_button, self.clear_button):
            button.setMinimumHeight(36)
            actions.addWidget(button)
        root.addLayout(actions)
        self.add_files_button.clicked.connect(self._choose_files)
        self.remove_button.clicked.connect(self._remove_selected)
        self.clear_button.clicked.connect(self._clear_queue)

        self.file_list = QListWidget()
        self.file_list.setAccessibleName("Office document conversion queue")
        self.file_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.file_list.setMinimumHeight(150)
        root.addWidget(self.file_list, 1)

        self.empty_label = QLabel(self._labels["empty"])
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty_label)

        group = QGroupBox(self._labels["format"])
        form = QFormLayout(group)
        self.output_format_combo = QComboBox()
        self.output_format_combo.setAccessibleName(self._labels["format"])
        form.addRow(self._labels["format"], self.output_format_combo)

        output_row = QHBoxLayout()
        self.output_directory_edit = QLineEdit(
            settings.output_directory or str(Path.home() / "Documents" / "IUC")
        )
        self.output_directory_edit.setAccessibleName(self._labels["output"])
        self.browse_output_button = QPushButton(self._labels["browse"])
        output_row.addWidget(self.output_directory_edit, 1)
        output_row.addWidget(self.browse_output_button)
        form.addRow(self._labels["output"], output_row)
        self.browse_output_button.clicked.connect(self._choose_output_directory)

        self.sheet_name_edit = QLineEdit()
        self.sheet_name_edit.setMaxLength(128)
        self.sheet_name_edit.setPlaceholderText(
            "Leave blank for a single-sheet workbook" if not self._my
            else "Worksheet တစ်ခုတည်းရှိလျှင် အလွတ်ထားနိုင်သည်"
        )
        form.addRow(self._labels["sheet"], self.sheet_name_edit)
        root.addWidget(group)

        footer = QHBoxLayout()
        self.start_button = QPushButton(self._labels["start"])
        self.start_button.setObjectName("primaryButton")
        self.cancel_button = QPushButton(self._labels["cancel"])
        self.start_button.setMinimumHeight(42)
        self.cancel_button.setMinimumHeight(42)
        footer.addWidget(self.start_button, 2)
        footer.addWidget(self.cancel_button, 1)
        root.addLayout(footer)
        self.start_button.clicked.connect(self._start)
        self.cancel_button.clicked.connect(self.cancel_active_jobs)

        self.progress_bar = AnimatedProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_label = QLabel(self._labels["ready"])
        self.progress_label.setObjectName("officeProgressStatus")
        root.addWidget(self.progress_bar)
        root.addWidget(self.progress_label)

        self.output_format_combo.currentIndexChanged.connect(self._sync_controls)
        self._update_empty_state()
        self._update_controls()

    def _selected_paths(self) -> tuple[Path, ...]:
        return tuple(
            Path(self.file_list.item(index).data(Qt.ItemDataRole.UserRole))
            for index in range(self.file_list.count())
        )

    def _input_extension(self) -> str | None:
        paths = self._selected_paths()
        if not paths:
            return None
        extensions = {path.suffix.lower() for path in paths}
        return next(iter(extensions)) if len(extensions) == 1 else None

    def _selected_format(self) -> str:
        return str(self.output_format_combo.currentData() or "")

    def _sync_formats(self) -> None:
        extension = self._input_extension()
        selected = self._selected_format()
        formats = _FORMATS.get(extension or "", ())
        self.output_format_combo.blockSignals(True)
        self.output_format_combo.clear()
        for label, value in formats:
            self.output_format_combo.addItem(label, value)
        restore = self.output_format_combo.findData(selected)
        if restore >= 0:
            self.output_format_combo.setCurrentIndex(restore)
        self.output_format_combo.blockSignals(False)
        self._sync_controls()

    def _sync_controls(self) -> None:
        busy = self._active_worker is not None
        extension = self._input_extension()
        all_sheets = extension == ".xlsx" and self._selected_format() == "zip"
        self.sheet_name_edit.setEnabled(
            extension == ".xlsx" and not all_sheets and not busy
        )
        self.output_format_combo.setEnabled(bool(_FORMATS.get(extension or "")) and not busy)

    def _add_files(self, names: list[str] | tuple[str, ...]) -> int:
        existing = {
            str(Path(self.file_list.item(index).data(Qt.ItemDataRole.UserRole)).resolve(strict=False))
            for index in range(self.file_list.count())
        }
        added = 0
        for name in names:
            path = Path(name).expanduser()
            if path.suffix.lower() not in _OFFICE_EXTENSIONS or not path.is_file():
                continue
            identity = str(path.resolve(strict=False))
            if identity in existing:
                continue
            item = QListWidgetItem(path.name)
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            item.setToolTip(str(path))
            self.file_list.addItem(item)
            existing.add(identity)
            added += 1
        self._sync_formats()
        self._update_empty_state()
        self._update_controls()
        return added

    def _choose_files(self) -> None:
        selected, _ = QFileDialog.getOpenFileNames(
            self,
            self._labels["dialog_files"],
            "",
            "Office Open XML (*.docx *.xlsx *.pptx)",
        )
        self._add_files(selected)

    def _choose_output_directory(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self, self._labels["dialog_folder"], self.output_directory_edit.text()
        )
        if selected:
            self.output_directory_edit.setText(selected)
            self.settings.output_directory = selected

    def _remove_selected(self) -> None:
        for item in self.file_list.selectedItems():
            self.file_list.takeItem(self.file_list.row(item))
        self._sync_formats()
        self._update_empty_state()
        self._update_controls()

    def _clear_queue(self) -> None:
        self.file_list.clear()
        self.sheet_name_edit.clear()
        self._sync_formats()
        self._update_empty_state()
        self._update_controls()

    def _update_empty_state(self) -> None:
        self.empty_label.setVisible(self.file_list.count() == 0)

    @staticmethod
    def _unique_output_path(stem: str, folder: Path, extension: str, reserved: set[Path]) -> Path:
        candidate = folder / f"{stem}.{extension}"
        index = 1
        while candidate.exists() or candidate.resolve(strict=False) in reserved:
            candidate = folder / f"{stem}_{index}.{extension}"
            index += 1
        reserved.add(candidate.resolve(strict=False))
        return candidate

    def _build_jobs(self) -> tuple[ConversionJob, ...]:
        paths = self._selected_paths()
        if not paths:
            raise ValueError(self._labels["no_files"])
        if len(paths) > MAX_BATCH_FILES:
            raise ValueError(self._labels["too_many"])
        extensions = {path.suffix.lower() for path in paths}
        if len(extensions) != 1 or next(iter(extensions)) not in _OFFICE_EXTENSIONS:
            raise ValueError(self._labels["same_type"])
        source_extension = next(iter(extensions))
        output_format = self._selected_format()
        allowed = {value for _, value in _FORMATS[source_extension]}
        if output_format not in allowed:
            raise ValueError(self._labels["format"])

        output_folder = Path(self.output_directory_edit.text()).expanduser()
        if not output_folder.is_absolute():
            raise ValueError(self._labels["folder_error"])
        output_folder.mkdir(parents=True, exist_ok=True)
        if not output_folder.is_dir():
            raise ValueError(self._labels["folder_error"])
        self.settings.output_directory = str(output_folder)

        options: dict[str, object] = {}
        sheet_name = self.sheet_name_edit.text().strip()
        if source_extension == ".xlsx" and sheet_name and output_format != "zip":
            options["sheet_name"] = sheet_name
        reserved: set[Path] = set()
        jobs: list[ConversionJob] = []
        for source in paths:
            output = self._unique_output_path(
                source.stem,
                output_folder,
                output_format,
                reserved,
            )
            jobs.append(self.job_manager.create_job(
                source,
                output,
                options=options,
            ))
        return tuple(jobs)

    def _start(self) -> None:
        if self._active_worker is not None:
            return
        try:
            jobs = self._build_jobs()
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Infinity Universal Converter", str(exc))
            return

        self._active_jobs = [job.job_id for job in jobs]
        self._job_items.clear()
        for job in jobs:
            item = next(
                (
                    self.file_list.item(index)
                    for index in range(self.file_list.count())
                    if Path(self.file_list.item(index).data(Qt.ItemDataRole.UserRole)) == job.input_path
                ),
                None,
            )
            if item is not None:
                self._job_items[job.job_id] = item
                item.setText(f"Queued · {job.input_path.name}")

        worker = ConversionBatchWorker(
            jobs,
            self.job_manager,
            self.conversion_service,
        )
        worker.signals.job_started.connect(self._on_job_started)
        worker.signals.job_succeeded.connect(self._on_job_succeeded)
        worker.signals.job_failed.connect(self._on_job_failed)
        worker.signals.job_cancelled.connect(self._on_job_cancelled)
        worker.signals.batch_progress.connect(self._on_progress)
        worker.signals.batch_finished.connect(self._on_finished)
        self._active_worker = worker
        self.progress_bar.setValue(0)
        self.progress_label.setText(self._labels["started"])
        self._update_controls()
        self.thread_pool.start(worker)

    def _on_job_started(self, job_id: str) -> None:
        item = self._job_items.get(job_id)
        if item is not None:
            item.setText(f"Processing · {item.data(Qt.ItemDataRole.UserRole)}")
        self.progress_label.setText(self._labels["processing"])

    def _on_job_succeeded(self, job_id: str, output_path: str) -> None:
        item = self._job_items.get(job_id)
        if item is not None:
            item.setText(f"Completed · {Path(output_path).name}")
            item.setToolTip(output_path)

    def _on_job_failed(self, job_id: str, message: str) -> None:
        item = self._job_items.get(job_id)
        if item is not None:
            item.setText(f"Failed · {item.data(Qt.ItemDataRole.UserRole)}")
            item.setToolTip(message)
        self.progress_label.setText(f"{self._labels['failed']}: {message}")

    def _on_job_cancelled(self, job_id: str) -> None:
        item = self._job_items.get(job_id)
        if item is not None:
            item.setText(f"Cancelled · {item.data(Qt.ItemDataRole.UserRole)}")
        self.progress_label.setText(self._labels["cancelled"])

    def _on_progress(self, completed: int, total: int) -> None:
        self.progress_bar.set_animated_value(int(completed * 100 / total) if total else 0)
        self.progress_label.setText(f"{completed}/{total} {self._labels['processed']}")

    def _on_finished(self) -> None:
        self._active_worker = None
        self._active_jobs = []
        self._update_controls()
        self.progress_label.setText(self._labels["done"])

    def cancel_active_jobs(self) -> None:
        if self._active_worker is None:
            return
        for job_id in self._active_jobs:
            self.job_manager.get_cancellation_token(job_id).request_cancel()
        self.cancel_button.setEnabled(False)
        self.progress_label.setText(self._labels["cancelling"])

    def _update_controls(self) -> None:
        busy = self._active_worker is not None
        has_files = self.file_list.count() > 0
        self.add_files_button.setEnabled(not busy)
        self.remove_button.setEnabled(has_files and not busy)
        self.clear_button.setEnabled(has_files and not busy)
        self.start_button.setEnabled(has_files and not busy)
        self.cancel_button.setEnabled(busy)
        self.output_directory_edit.setEnabled(not busy)
        self.browse_output_button.setEnabled(not busy)
        self.sheet_name_edit.setEnabled(
            not busy
            and self._input_extension() == ".xlsx"
            and self._selected_format() != "zip"
        )
        self._sync_controls()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() and any(
            url.isLocalFile() for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        self._add_files(paths)
        event.acceptProposedAction()
