"""PDF Tools desktop workflow with ephemeral password handling."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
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
    QSpinBox,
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

_PDF_EXTENSIONS = {".pdf"}
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
_OPERATIONS = (
    ("PDF → Images (ZIP)", "render"),
    ("PDF → Split pages (ZIP)", "split"),
    ("PDF → Extract pages", "extract"),
    ("PDF → Merge files", "merge"),
    ("PDF → Optimize (lossless)", "compress"),
    ("Images → Multi-page PDF", "images_to_pdf"),
    ("PDF → Searchable PDF (OCR)", "ocr_pdf"),
)


class PdfToolsPanel(QWidget):
    """Queue PDF/image jobs and execute them on the shared background thread pool."""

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
        self._active_worker: ConversionBatchWorker | None = None
        self._active_jobs: list[str] = []
        self._job_items: dict[str, list[QListWidgetItem]] = {}
        # Runtime-only operation labels keep history storage free of options
        # (including ephemeral secrets) while preserving completion reporting.
        self._job_operations: dict[str, str] = {}
        self.setAcceptDrops(True)
        self._my = settings.language == "my"
        self._labels = {
            "add": "ဖိုင်များထည့်ရန်" if self._my else "Add files",
            "remove": "ရွေးထားသည်ကို ဖယ်ရှားရန်" if self._my else "Remove selected",
            "clear": "Queue ရှင်းရန်" if self._my else "Clear queue",
            "output": "သိမ်းဆည်းမည့် Folder" if self._my else "Output folder",
            "browse": "ရွေးချယ်ရန်" if self._my else "Browse",
            "operation": "လုပ်ဆောင်ချက်" if self._my else "Operation",
            "pages": "စာမျက်နှာအပိုင်းအခြား" if self._my else "Page range",
            "all_pages": "စာမျက်နှာအားလုံး" if self._my else "All pages",
            "start_page": "စတင်စာမျက်နှာ" if self._my else "Start page",
            "end_page": "ဆုံးစာမျက်နှာ (0 = နောက်ဆုံး)" if self._my else "End page (0 = last)",
            "dpi": "Resolution (DPI)" if self._my else "Resolution (DPI)",
            "image_format": "ပုံအမျိုးအစား" if self._my else "Image format",
            "quality": "Quality" if self._my else "Quality",
            "background": "နောက်ခံအရောင်" if self._my else "Background color",
            "password": "PDF Password (မသိမ်းဆည်းပါ)" if self._my else "PDF password (not saved)",
            "ocr_language": "OCR ဘာသာစကား" if self._my else "OCR language",
            "psm": "စာမျက်နှာဖွဲ့စည်းပုံ" if self._my else "Page segmentation",
            "ocr_both": "မြန်မာ + English" if self._my else "Myanmar + English",
            "ocr_mya": "မြန်မာ",
            "ocr_eng": "English",
            "start": "စတင်မည်" if self._my else "Start",
            "cancel": "ပယ်ဖျက်ရန်" if self._my else "Cancel",
            "empty": "PDF သို့မဟုတ် Image ဖိုင်များထည့်ပါ" if self._my else "Add PDF or image files",
            "ready": "အသင့်ဖြစ်ပါပြီ • Offline" if self._my else "Ready • Offline",
            "files_dialog": "PDF / Image ဖိုင်များရွေးချယ်ရန်" if self._my else "Select PDF / image files",
            "folder_dialog": "Output Folder ရွေးချယ်ရန်" if self._my else "Select output folder",
            "no_files": "လုပ်ဆောင်ရန် ဖိုင်များထည့်ပါ။" if self._my else "Add files before starting.",
            "invalid_inputs": "ရွေးချယ်ထားသော Operation နှင့် ဖိုင်အမျိုးအစား မကိုက်ညီပါ။" if self._my else "The selected operation does not match the queued file types.",
            "need_two": "Merge အတွက် PDF အနည်းဆုံး ၂ ဖိုင်လိုအပ်သည်။" if self._my else "Merge requires at least two PDF files.",
            "too_many": "ဖိုင် ၅၁ ဖိုင်ထက် မကျော်ရပါ။" if self._my else "A job may contain at most 51 input files.",
            "started": "PDF လုပ်ဆောင်မှု စတင်ပါပြီ…" if self._my else "PDF operation started…",
            "processing": "လုပ်ဆောင်နေသည်" if self._my else "Processing",
            "failed": "မအောင်မြင်ပါ" if self._my else "Failed",
            "cancelled": "ပယ်ဖျက်ပြီး" if self._my else "Cancelled",
            "cancelling": "ပယ်ဖျက်ရန် တောင်းဆိုထားသည်…" if self._my else "Cancellation requested…",
            "batch_done": "လုပ်ဆောင်မှု ပြီးဆုံးပါပြီ" if self._my else "PDF batch finished",
            "folder_error": "Output Folder ကို အသုံးပြု၍မရပါ" if self._my else "Output folder is unavailable",
            "processed": "လုပ်ဆောင်ပြီး" if self._my else "processed",
        }

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(10)
        subtitle = QLabel(
            "PDF Tools — အင်တာနက်မလိုဘဲ အသုံးပြုနိုင်သည်"
            if self._my else "PDF Tools — Offline"
        )
        subtitle.setObjectName("pdfToolsSubtitle")
        root.addWidget(subtitle)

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
        self.file_list.setAccessibleName("PDF Tools input queue")
        self.file_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.file_list.setMinimumHeight(150)
        root.addWidget(self.file_list, 1)

        self.empty_label = QLabel(self._labels["empty"])
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty_label)

        group = QGroupBox(self._labels["operation"])
        form = QFormLayout(group)
        self.operation_combo = QComboBox()
        for label, operation in _OPERATIONS:
            self.operation_combo.addItem(label, operation)
        form.addRow(self._labels["operation"], self.operation_combo)

        output_row = QHBoxLayout()
        self.output_directory_edit = QLineEdit(
            settings.output_directory or str(Path.home() / "Documents" / "IUC")
        )
        self.browse_output_button = QPushButton(self._labels["browse"])
        output_row.addWidget(self.output_directory_edit, 1)
        output_row.addWidget(self.browse_output_button)
        form.addRow(self._labels["output"], output_row)
        self.browse_output_button.clicked.connect(self._choose_output_directory)

        self.all_pages_checkbox = QCheckBox(self._labels["all_pages"])
        self.all_pages_checkbox.setChecked(True)
        self.page_start_spin = QSpinBox()
        self.page_start_spin.setRange(1, 2000)
        self.page_start_spin.setValue(1)
        self.page_end_spin = QSpinBox()
        self.page_end_spin.setRange(0, 2000)
        self.page_end_spin.setValue(0)
        form.addRow(self._labels["pages"], self.all_pages_checkbox)
        form.addRow(self._labels["start_page"], self.page_start_spin)
        form.addRow(self._labels["end_page"], self.page_end_spin)

        self.dpi_spin = QSpinBox()
        self.dpi_spin.setRange(72, 300)
        self.dpi_spin.setValue(150)
        form.addRow(self._labels["dpi"], self.dpi_spin)

        self.image_format_combo = QComboBox()
        for label, fmt in (("PNG", "png"), ("JPEG", "jpg"), ("WEBP", "webp")):
            self.image_format_combo.addItem(label, fmt)
        form.addRow(self._labels["image_format"], self.image_format_combo)

        self.quality_spin = QSpinBox()
        self.quality_spin.setRange(1, 100)
        self.quality_spin.setValue(90)
        form.addRow(self._labels["quality"], self.quality_spin)

        self.background_edit = QLineEdit("#FFFFFF")
        self.background_edit.setMaxLength(7)
        form.addRow(self._labels["background"], self.background_edit)

        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setMaxLength(1024)
        self.password_edit.setAccessibleName(self._labels["password"])
        form.addRow(self._labels["password"], self.password_edit)

        self.ocr_language_combo = QComboBox()
        self.ocr_language_combo.addItem(self._labels["ocr_both"], "eng+mya")
        self.ocr_language_combo.addItem(self._labels["ocr_mya"], "mya")
        self.ocr_language_combo.addItem(self._labels["ocr_eng"], "eng")
        self.ocr_language_combo.setAccessibleName(self._labels["ocr_language"])
        form.addRow(self._labels["ocr_language"], self.ocr_language_combo)
        self.psm_combo = QComboBox()
        self.psm_combo.setAccessibleName(self._labels["psm"])
        for label, value in (
            (("အလိုအလျောက် OSD (1)" if self._my else "Auto + OSD (1)"), 1),
            (("အလိုအလျောက် (3)" if self._my else "Auto (3)"), 3),
            (("ကော်လံ (4)" if self._my else "Column (4)"), 4),
            (("ဒေါင်လိုက် (5)" if self._my else "Vertical block (5)"), 5),
            (("စာပိုဒ် (6)" if self._my else "Block (6)"), 6),
            (("စာကြောင်း (7)" if self._my else "Single line (7)"), 7),
            (("နေရာကွက် (11) • အကြံပြု" if self._my else "Sparse text (11) • Recommended"), 11),
            (("Sparse + OSD (12)" if self._my else "Sparse + OSD (12)"), 12),
            (("Raw line (13)" if self._my else "Raw line (13)"), 13),
        ):
            self.psm_combo.addItem(label, value)
        self.psm_combo.setCurrentIndex(self.psm_combo.findData(11))
        self.psm_combo.setToolTip(
            "Synthetic Pyidaungsu corpus မှ CER အနည်းဆုံးရရှိသော စတင်ရွေးချယ်မှုဖြစ်သည်။ လက်တွေ့ PDF များအတွက် အခြား PSM များကိုလည်း စမ်းသပ်ပါ။"
            if self._my
            else "Lowest CER on the synthetic Pyidaungsu corpus. Real PDFs may need a different PSM; compare modes when necessary."
        )
        form.addRow(self._labels["psm"], self.psm_combo)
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
        self.progress_label.setObjectName("pdfProgressStatus")
        root.addWidget(self.progress_bar)
        root.addWidget(self.progress_label)

        self.operation_combo.currentIndexChanged.connect(self._sync_operation_controls)
        self.all_pages_checkbox.toggled.connect(self._sync_operation_controls)
        self.image_format_combo.currentIndexChanged.connect(self._sync_operation_controls)
        self._sync_operation_controls()
        self._update_controls()

    def _operation(self) -> str:
        return str(self.operation_combo.currentData())

    def _sync_operation_controls(self) -> None:
        operation = self._operation()
        busy = self._active_worker is not None
        page_operation = operation in {"render", "split", "extract", "ocr_pdf"}
        render_operation = operation == "render"
        images_operation = operation == "images_to_pdf"
        ocr_operation = operation == "ocr_pdf"
        self.all_pages_checkbox.setEnabled(page_operation and not busy)
        page_fields = page_operation and not self.all_pages_checkbox.isChecked() and not busy
        self.page_start_spin.setEnabled(page_fields)
        self.page_end_spin.setEnabled(page_fields)
        self.dpi_spin.setEnabled((render_operation or images_operation or ocr_operation) and not busy)
        self.image_format_combo.setEnabled(render_operation and not busy)
        quality_enabled = (
            render_operation and self.image_format_combo.currentData() in {"jpg", "webp"}
        ) or images_operation
        self.quality_spin.setEnabled(quality_enabled and not busy)
        self.background_edit.setEnabled(images_operation and not busy)
        self.ocr_language_combo.setEnabled(ocr_operation and not busy)
        self.psm_combo.setEnabled(ocr_operation and not busy)
        self.password_edit.setEnabled(not busy)

    def _add_files(self, file_names: list[str] | tuple[str, ...]) -> int:
        existing = {
            str(Path(self.file_list.item(i).data(Qt.ItemDataRole.UserRole)).resolve(strict=False))
            for i in range(self.file_list.count())
        }
        added = 0
        for file_name in file_names:
            path = Path(file_name).expanduser()
            if not path.is_file() or path.suffix.lower() not in (_PDF_EXTENSIONS | _IMAGE_EXTENSIONS):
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
        self._update_empty_state()
        self._update_controls()
        return added

    def _choose_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            self._labels["files_dialog"],
            "",
            "PDF and images (*.pdf *.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)",
        )
        self._add_files(files)

    def _choose_output_directory(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self, self._labels["folder_dialog"], self.output_directory_edit.text()
        )
        if selected:
            self.output_directory_edit.setText(selected)
            self.settings.output_directory = selected

    def _remove_selected(self) -> None:
        for item in self.file_list.selectedItems():
            self.file_list.takeItem(self.file_list.row(item))
        self._update_empty_state()
        self._update_controls()

    def _clear_queue(self) -> None:
        self.file_list.clear()
        self._update_empty_state()
        self._update_controls()

    def _update_empty_state(self) -> None:
        self.empty_label.setVisible(self.file_list.count() == 0)

    @staticmethod
    def _unique_output_path(
        stem: str, folder: Path, extension: str, reserved: set[Path]
    ) -> Path:
        candidate = folder / f"{stem}.{extension}"
        number = 1
        while candidate.exists() or candidate in reserved:
            candidate = folder / f"{stem}_{number}.{extension}"
            number += 1
        reserved.add(candidate)
        return candidate

    def _selected_paths(self) -> tuple[Path, ...]:
        return tuple(
            Path(self.file_list.item(i).data(Qt.ItemDataRole.UserRole))
            for i in range(self.file_list.count())
        )

    def _build_jobs(
        self,
    ) -> tuple[tuple[ConversionJob, ...], dict[str, dict[str, object]]]:
        paths = self._selected_paths()
        operation = self._operation()
        if not paths:
            raise ValueError(self._labels["no_files"])
        if len(paths) > MAX_BATCH_FILES:
            raise ValueError(self._labels["too_many"])

        required_extensions = _IMAGE_EXTENSIONS if operation == "images_to_pdf" else _PDF_EXTENSIONS
        if any(path.suffix.lower() not in required_extensions for path in paths):
            raise ValueError(self._labels["invalid_inputs"])
        if operation == "merge" and len(paths) < 2:
            raise ValueError(self._labels["need_two"])

        output_folder = Path(self.output_directory_edit.text()).expanduser()
        if not output_folder.is_absolute():
            raise ValueError(self._labels["folder_error"])
        output_folder.mkdir(parents=True, exist_ok=True)
        if not output_folder.is_dir():
            raise ValueError(self._labels["folder_error"])
        self.settings.output_directory = str(output_folder)

        options: dict[str, object] = {"operation": operation}
        if operation in {"render", "images_to_pdf", "ocr_pdf"}:
            options["dpi"] = self.dpi_spin.value()
        if operation == "ocr_pdf":
            options["languages"] = str(self.ocr_language_combo.currentData())
            options["psm"] = int(self.psm_combo.currentData())
        if operation == "render":
            image_format = str(self.image_format_combo.currentData())
            options["image_format"] = image_format
            if image_format in {"jpg", "webp"}:
                options["quality"] = self.quality_spin.value()
        elif operation == "images_to_pdf":
            options["quality"] = self.quality_spin.value()
            options["background"] = self.background_edit.text().strip()

        if operation in {"render", "split", "extract", "ocr_pdf"} and not self.all_pages_checkbox.isChecked():
            start_page = self.page_start_spin.value()
            end_page = self.page_end_spin.value()
            if end_page and end_page < start_page:
                raise ValueError("End page must be greater than or equal to start page")
            options["page_start"] = start_page
            if end_page:
                options["page_end"] = end_page

        reserved: set[Path] = set()
        jobs: list[ConversionJob] = []
        if operation in {"merge", "images_to_pdf"}:
            output_stem = "merged" if operation == "merge" else "images"
            output = self._unique_output_path(output_stem, output_folder, "pdf", reserved)
            jobs.append(
                self.job_manager.create_job(
                    paths[0],
                    output,
                    options=options,
                    additional_input_paths=paths[1:],
                )
            )
        else:
            extension = "zip" if operation in {"render", "split"} else "pdf"
            suffix = {
                "render": "_images",
                "split": "_split",
                "extract": "_pages",
                "compress": "_optimized",
                "ocr_pdf": "_searchable",
            }[operation]
            for source in paths:
                output = self._unique_output_path(
                    f"{source.stem}{suffix}", output_folder, extension, reserved
                )
                jobs.append(self.job_manager.create_job(source, output, options=options))

        password = self.password_edit.text()
        ephemeral = (
            {job.job_id: {"password": password} for job in jobs}
            if password
            else {}
        )
        return tuple(jobs), ephemeral

    def _start(self) -> None:
        if self._active_worker is not None:
            return
        try:
            jobs, ephemeral = self._build_jobs()
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "IUC PDF Tools", str(exc))
            return

        self._active_jobs = [job.job_id for job in jobs]
        operation = self._operation()
        self._job_operations = {
            job.job_id: operation for job in jobs
        }
        self._job_items.clear()
        if len(jobs) == 1 and len(self._selected_paths()) > 1:
            items = [self.file_list.item(i) for i in range(self.file_list.count())]
            self._job_items[jobs[0].job_id] = items
            for item in items:
                item.setText(f"Queued · {item.data(Qt.ItemDataRole.UserRole)}")
        else:
            for job in jobs:
                source_path = job.input_path
                match = next(
                    (
                        self.file_list.item(i)
                        for i in range(self.file_list.count())
                        if Path(self.file_list.item(i).data(Qt.ItemDataRole.UserRole)) == source_path
                    ),
                    None,
                )
                if match is not None:
                    self._job_items[job.job_id] = [match]
                    match.setText(f"Queued · {job.input_path.name}")

        worker = ConversionBatchWorker(
            jobs,
            self.job_manager,
            self.conversion_service,
            ephemeral_options=ephemeral,
        )
        for values in ephemeral.values():
            values.clear()
        ephemeral.clear()
        worker.signals.job_started.connect(self._on_job_started)
        worker.signals.job_succeeded.connect(self._on_job_succeeded)
        worker.signals.job_failed.connect(self._on_job_failed)
        worker.signals.job_cancelled.connect(self._on_job_cancelled)
        worker.signals.batch_progress.connect(self._on_progress)
        worker.signals.batch_finished.connect(self._on_finished)
        self._active_worker = worker
        self.password_edit.clear()
        self.progress_bar.setValue(0)
        self.progress_label.setText(self._labels["started"])
        self._update_controls()
        self.thread_pool.start(worker)

    def _on_job_started(self, job_id: str) -> None:
        for item in self._job_items.get(job_id, []):
            item.setText(f"Processing · {item.data(Qt.ItemDataRole.UserRole)}")
        self.progress_label.setText(self._labels["processing"])

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        value = float(size_bytes)
        for unit in ("B", "KiB", "MiB", "GiB"):
            if value < 1024 or unit == "GiB":
                return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
            value /= 1024
        return f"{value:.1f} GiB"

    def _on_job_succeeded(self, job_id: str, output_path: str) -> None:
        job = self.job_manager.get_job(job_id)
        output_file = Path(output_path)
        tooltip = output_path
        label = f"Completed · {output_file.name}"
        operation = self._job_operations.get(job_id) or job.options.get("operation")
        if operation == "compress":
            input_bytes = job.input_path.stat().st_size
            output_bytes = output_file.stat().st_size
            delta = output_bytes - input_bytes
            delta_percent = (delta / input_bytes * 100) if input_bytes else 0.0
            sign = "+" if delta > 0 else ""
            tooltip = (
                f"Input: {self._format_size(input_bytes)} ({input_bytes:,} bytes)\n"
                f"Output: {self._format_size(output_bytes)} ({output_bytes:,} bytes)\n"
                f"Change: {sign}{delta_percent:.1f}%"
            )
            label = (
                f"Optimized · {output_file.name} · "
                f"{self._format_size(output_bytes)}"
            )
        for item in self._job_items.get(job_id, []):
            item.setText(label)
            item.setToolTip(tooltip)

    def _on_job_failed(self, job_id: str, message: str) -> None:
        for item in self._job_items.get(job_id, []):
            item.setText(f"Failed · {item.data(Qt.ItemDataRole.UserRole)}")
            item.setToolTip(message)
        self.progress_label.setText(f"{self._labels['failed']}: {message}")

    def _on_job_cancelled(self, job_id: str) -> None:
        for item in self._job_items.get(job_id, []):
            item.setText(f"Cancelled · {item.data(Qt.ItemDataRole.UserRole)}")
        self.progress_label.setText(self._labels["cancelled"])

    def _on_progress(self, completed: int, total: int) -> None:
        self.progress_bar.set_animated_value(int(completed * 100 / total) if total else 0)
        self.progress_label.setText(f"{completed}/{total} {self._labels['processed']}")

    def _on_finished(self) -> None:
        self._active_worker = None
        self._active_jobs = []
        self._job_operations.clear()
        self._update_controls()
        self.progress_label.setText(self._labels["batch_done"])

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
        self.operation_combo.setEnabled(not busy)
        self.output_directory_edit.setEnabled(not busy)
        self.browse_output_button.setEnabled(not busy)
        self._sync_operation_controls()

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
