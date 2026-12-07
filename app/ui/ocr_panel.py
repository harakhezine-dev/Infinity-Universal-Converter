"""Offline image-to-text OCR batch workflow."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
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

_OCR_EXTENSIONS = {".bmp", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}


class OCRToolsPanel(QWidget):
    """Queue raster images and perform bundled English/Myanmar OCR offline."""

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
            "title": "အင်္ဂလိပ် / မြန်မာ OCR" if self._my else "English / Myanmar OCR",
            "subtitle": "Bundled Tesseract ဖြင့် Offline OCR လုပ်ဆောင်ရန်" if self._my else "Run offline OCR using the application-bundled Tesseract runtime",
            "add": "ပုံဖိုင်များထည့်ရန်" if self._my else "Add images",
            "remove": "ရွေးထားသည်ကို ဖယ်ရှားရန်" if self._my else "Remove selected",
            "clear": "Queue ရှင်းရန်" if self._my else "Clear queue",
            "language": "OCR ဘာသာစကား" if self._my else "OCR language",
            "format": "ထွက်ရှိမည့်ပုံစံ" if self._my else "Output format",
            "text": "Plain text (.txt)" if self._my else "Plain text (.txt)",
            "pdf": "Searchable PDF (.pdf)" if self._my else "Searchable PDF (.pdf)",
            "output": "သိမ်းဆည်းမည့် Folder" if self._my else "Output folder",
            "browse": "ရွေးချယ်ရန်" if self._my else "Browse",
            "start": "OCR စတင်ရန်" if self._my else "Start OCR",
            "cancel": "ပယ်ဖျက်ရန်" if self._my else "Cancel",
            "ready": "အသင့်ဖြစ်ပါပြီ • Offline" if self._my else "Ready • Offline",
            "started": "OCR စတင်ပါပြီ…" if self._my else "OCR started…",
            "processing": "ဖတ်ရှုနေသည်" if self._my else "Recognizing text",
            "failed": "မအောင်မြင်ပါ" if self._my else "Failed",
            "cancelled": "ပယ်ဖျက်ပြီး" if self._my else "Cancelled",
            "cancelling": "ပယ်ဖျက်ရန် တောင်းဆိုထားသည်…" if self._my else "Cancellation requested…",
            "done": "OCR လုပ်ဆောင်မှု ပြီးဆုံးပါပြီ" if self._my else "OCR batch finished",
            "processed": "လုပ်ဆောင်ပြီး" if self._my else "processed",
            "dialog_files": "OCR ပုံဖိုင်များရွေးချယ်ရန်" if self._my else "Select images for OCR",
            "dialog_folder": "Output Folder ရွေးချယ်ရန်" if self._my else "Select output folder",
            "empty": "PNG, JPEG, WEBP, BMP သို့မဟုတ် TIFF ဖိုင်များထည့်ပါ" if self._my else "Add PNG, JPEG, WEBP, BMP or TIFF images",
            "no_files": "OCR လုပ်ရန် ပုံဖိုင်များထည့်ပါ။" if self._my else "Add images before starting OCR.",
            "too_many": "ဖိုင် ၅၁ ဖိုင်ထက် မကျော်ရပါ။" if self._my else "A batch may contain at most 51 images.",
            "folder_error": "Output Folder ကို အသုံးပြု၍မရပါ" if self._my else "The output folder is unavailable",
            "privacy": "ပုံဖိုင်များကို စက်တွင်းတွင်သာ လုပ်ဆောင်ပြီး TXT သို့မဟုတ် searchable PDF အဖြစ် သိမ်းဆည်းသည်။" if self._my else "Images are processed locally. Results can be saved as plain text or searchable PDF.",
            "lang_eng": "English",
            "lang_mya": "မြန်မာ",
            "lang_both": "English + မြန်မာ",
            "psm": "စာမျက်နှာဖွဲ့စည်းပုံ" if self._my else "Page segmentation",
        }

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(10)
        title = QLabel(self._labels["title"])
        title.setObjectName("ocrToolsTitle")
        root.addWidget(title)
        subtitle = QLabel(self._labels["subtitle"])
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)
        privacy = QLabel(self._labels["privacy"])
        privacy.setWordWrap(True)
        privacy.setObjectName("ocrPrivacyNotice")
        root.addWidget(privacy)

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
        self.file_list.setAccessibleName("OCR image queue")
        self.file_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.file_list.setMinimumHeight(160)
        root.addWidget(self.file_list, 1)

        self.empty_label = QLabel(self._labels["empty"])
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty_label)

        options = QHBoxLayout()
        self.language_combo = QComboBox()
        self.language_combo.setAccessibleName(self._labels["language"])
        self.language_combo.addItem(self._labels["lang_both"], "eng+mya")
        self.language_combo.addItem(self._labels["lang_eng"], "eng")
        self.language_combo.addItem(self._labels["lang_mya"], "mya")
        options.addWidget(QLabel(self._labels["language"]))
        options.addWidget(self.language_combo, 1)
        self.output_format_combo = QComboBox()
        self.output_format_combo.setAccessibleName(self._labels["format"])
        self.output_format_combo.addItem(self._labels["text"], "txt")
        self.output_format_combo.addItem(self._labels["pdf"], "pdf")
        options.addWidget(QLabel(self._labels["format"]))
        options.addWidget(self.output_format_combo, 1)
        self.psm_combo = QComboBox()
        self.psm_combo.setAccessibleName(self._labels["psm"])
        psm_labels = (
            ("အလိုအလျောက် OSD (1)" if self._my else "Auto + OSD (1)", 1),
            ("အလိုအလျောက် (3)" if self._my else "Auto (3)", 3),
            ("ကော်လံ (4)" if self._my else "Column (4)", 4),
            ("ဒေါင်လိုက် (5)" if self._my else "Vertical block (5)", 5),
            ("စာပိုဒ် (6)" if self._my else "Block (6)", 6),
            ("စာကြောင်း (7)" if self._my else "Single line (7)", 7),
            ("နေရာကွက် (11) • အကြံပြု" if self._my else "Sparse text (11) • Recommended", 11),
            ("OSD ပါသော Sparse (12)" if self._my else "Sparse + OSD (12)", 12),
            ("Raw line (13)", 13),
        )
        for label, value in psm_labels:
            self.psm_combo.addItem(label, value)
        self.psm_combo.setCurrentIndex(self.psm_combo.findData(11))
        self.psm_combo.setToolTip(
            "Synthetic Pyidaungsu corpus မှ CER အနည်းဆုံးရရှိသော စတင်ရွေးချယ်မှုဖြစ်သည်။ လက်တွေ့စာရွက်စာတမ်းအလိုက် အခြား PSM များကိုလည်း စမ်းသပ်ပါ။"
            if self._my
            else "Lowest CER on the synthetic Pyidaungsu corpus. Real documents may need a different PSM; compare modes when necessary."
        )
        options.addWidget(QLabel(self._labels["psm"]))
        options.addWidget(self.psm_combo, 1)
        root.addLayout(options)

        output_row = QHBoxLayout()
        self.output_directory_edit = QLineEdit(
            settings.output_directory or str(Path.home() / "Documents" / "IUC")
        )
        self.output_directory_edit.setAccessibleName(self._labels["output"])
        self.browse_output_button = QPushButton(self._labels["browse"])
        output_row.addWidget(QLabel(self._labels["output"]))
        output_row.addWidget(self.output_directory_edit, 1)
        output_row.addWidget(self.browse_output_button)
        root.addLayout(output_row)
        self.browse_output_button.clicked.connect(self._choose_output_directory)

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
        self.progress_label.setObjectName("ocrProgressStatus")
        root.addWidget(self.progress_bar)
        root.addWidget(self.progress_label)

        self._update_empty_state()
        self._update_controls()

    def _selected_paths(self) -> tuple[Path, ...]:
        return tuple(
            Path(self.file_list.item(index).data(Qt.ItemDataRole.UserRole))
            for index in range(self.file_list.count())
        )

    def _add_files(self, names: list[str] | tuple[str, ...]) -> int:
        existing = {
            str(Path(self.file_list.item(index).data(Qt.ItemDataRole.UserRole)).resolve(strict=False))
            for index in range(self.file_list.count())
        }
        added = 0
        for name in names:
            path = Path(name).expanduser()
            if path.suffix.lower() not in _OCR_EXTENSIONS or not path.is_file():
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
        selected, _ = QFileDialog.getOpenFileNames(
            self,
            self._labels["dialog_files"],
            "",
            "Raster images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)",
        )
        self._add_files(selected)

    def _choose_output_directory(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            self._labels["dialog_folder"],
            self.output_directory_edit.text(),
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
        stem: str,
        folder: Path,
        reserved: set[Path],
        extension: str,
    ) -> Path:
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
        output_folder = Path(self.output_directory_edit.text()).expanduser()
        if not output_folder.is_absolute():
            raise ValueError(self._labels["folder_error"])
        output_folder.mkdir(parents=True, exist_ok=True)
        if not output_folder.is_dir():
            raise ValueError(self._labels["folder_error"])
        self.settings.output_directory = str(output_folder)

        output_format = str(self.output_format_combo.currentData())
        options = {
            "operation": "ocr",
            "languages": str(self.language_combo.currentData()),
            "psm": int(self.psm_combo.currentData()),
        }
        reserved: set[Path] = set()
        jobs: list[ConversionJob] = []
        for source in paths:
            output = self._unique_output_path(
                source.stem,
                output_folder,
                reserved,
                output_format,
            )
            jobs.append(self.job_manager.create_job(source, output, options=options))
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
            for index in range(self.file_list.count()):
                item = self.file_list.item(index)
                if Path(item.data(Qt.ItemDataRole.UserRole)) == job.input_path:
                    item.setText(f"Queued · {job.input_path.name}")
                    self._job_items[job.job_id] = item
                    break

        worker = ConversionBatchWorker(jobs, self.job_manager, self.conversion_service)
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
            item.setText(f"Processing · {Path(item.data(Qt.ItemDataRole.UserRole)).name}")
        self.progress_label.setText(self._labels["processing"])

    def _on_job_succeeded(self, job_id: str, output_path: str) -> None:
        item = self._job_items.get(job_id)
        if item is not None:
            item.setText(f"Completed · {Path(output_path).name}")
            item.setToolTip(output_path)

    def _on_job_failed(self, job_id: str, message: str) -> None:
        item = self._job_items.get(job_id)
        if item is not None:
            item.setText(f"Failed · {Path(item.data(Qt.ItemDataRole.UserRole)).name}")
            item.setToolTip(message)
        self.progress_label.setText(f"{self._labels['failed']}: {message}")

    def _on_job_cancelled(self, job_id: str) -> None:
        item = self._job_items.get(job_id)
        if item is not None:
            item.setText(f"Cancelled · {Path(item.data(Qt.ItemDataRole.UserRole)).name}")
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
        self.language_combo.setEnabled(not busy)
        self.output_format_combo.setEnabled(not busy)
        self.output_directory_edit.setEnabled(not busy)
        self.browse_output_button.setEnabled(not busy)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        self._add_files(paths)
        event.acceptProposedAction()
