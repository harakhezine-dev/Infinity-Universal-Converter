"""IUC desktop interface for queued raster image conversion."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThreadPool, Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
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
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.core.identity import APP_DISPLAY_NAME, APP_ICON_PATH, APP_SHORT_NAME
from app.core.limits import MAX_BATCH_FILES
from app.core.settings import AppSettings
from app.engines.builtin import create_default_engine_registry
from app.jobs import JobManager
from app.models.contracts import ConversionJob
from app.services.conversion_service import ConversionService
from app.workers.image_conversion import ImageConversionBatchWorker
from app.ui.pdf_panel import PdfToolsPanel
from app.ui.office_panel import OfficeToolsPanel
from app.ui.ocr_panel import OCRToolsPanel
from app.ui.history_panel import JobHistoryPanel
from app.ui.command_palette import CommandPalette, PaletteCommand
from app.ui.theme import AnimatedProgressBar, AnimatedTabWidget, apply_theme
from app.ui.license_dialog import LicenseDialog

_TRANSLATIONS = {
    "my": {
        "subtitle": "ပုံများကို လုံခြုံစွာ၊ Offline ဖြင့် ပြောင်းလဲရန်",
        "theme": "အသွင်အပြင်",
        "theme_system": "စနစ်အတိုင်း",
        "theme_light": "အလင်းရောင်",
        "theme_dark": "အမှောင်",
        "reduce_motion": "လှုပ်ရှားမှု လျှော့ရန်",
        "font_warning": "Pyidaungsu font များကို ဖွင့်မရပါ။ Application installation ကို Repair လုပ်ပါ။",
        "add_files": "ပုံဖိုင်များထည့်ရန်",
        "remove": "ရွေးထားသည်ကို ဖယ်ရှားရန်",
        "clear": "Queue ရှင်းရန်",
        "output": "သိမ်းဆည်းမည့် Folder",
        "browse": "ရွေးချယ်ရန်",
        "format": "Output Format",
        "quality": "Quality",
        "background": "Background",
        "lossless": "WebP Lossless",
        "select_frame": "Frame / Page ကို ရွေးမည်",
        "frame": "Frame Index (0 မှစ)",
        "start": "ပြောင်းလဲရန် စတင်မည်",
        "cancel": "ပယ်ဖျက်ရန်",
        "empty": "စတင်ရန် PNG, JPEG, WEBP, BMP သို့မဟုတ် TIFF ပုံများ ထည့်ပါ",
        "ready": "အသင့်ဖြစ်ပါပြီ • Offline",
        "dialog_files": "Image ဖိုင်များရွေးချယ်ရန်",
        "dialog_folder": "Output Folder ရွေးချယ်ရန်",
        "no_files": "ပြောင်းလဲရန် ပုံဖိုင်များ ထည့်သွင်းပါ။",
        "too_many": "တစ်ကြိမ်လျှင် ပုံဖိုင် ၅၁ ဖိုင်ထက် ပိုမထည့်နိုင်ပါ။",
        "unsupported": "မထောက်ပံ့သော Image ဖိုင်",
        "busy": "ပြောင်းလဲနေပါသည်။ ပြီးဆုံးသည်အထိ စောင့်ပါ သို့မဟုတ် Cancel လုပ်ပါ။",
        "started": "ပြောင်းလဲမှု စတင်နေပါသည်…",
        "completed": "ပြီးစီး",
        "processed": "လုပ်ဆောင်ပြီး",
        "failed": "မအောင်မြင်ပါ",
        "cancelled": "ပယ်ဖျက်ပြီး",
        "batch_done": "Batch ပြီးဆုံးပါပြီ",
        "cancelling": "ပယ်ဖျက်ရန် တောင်းဆိုထားသည်…",
        "folder_error": "Output Folder ကို ဖန်တီး/အသုံးပြု၍ မရပါ",
    },
    "en": {
        "subtitle": "Convert raster images securely and offline",
        "theme": "Appearance",
        "theme_system": "System",
        "theme_light": "Light",
        "theme_dark": "Dark",
        "reduce_motion": "Reduce motion",
        "font_warning": "Pyidaungsu fonts could not be loaded. Repair the application installation.",
        "add_files": "Add images",
        "remove": "Remove selected",
        "clear": "Clear queue",
        "output": "Output folder",
        "browse": "Browse",
        "format": "Output format",
        "quality": "Quality",
        "background": "Background",
        "lossless": "WebP lossless",
        "select_frame": "Select frame / page",
        "frame": "Frame index (zero-based)",
        "start": "Start conversion",
        "cancel": "Cancel batch",
        "empty": "Add PNG, JPEG, WEBP, BMP or TIFF images to get started",
        "ready": "Ready • Offline",
        "dialog_files": "Select image files",
        "dialog_folder": "Select output folder",
        "no_files": "Add image files before starting conversion.",
        "too_many": "A batch may contain at most 51 images.",
        "unsupported": "Unsupported image file",
        "busy": "A batch is running. Wait for it to finish or cancel it.",
        "started": "Conversion started…",
        "completed": "Completed",
        "processed": "processed",
        "failed": "Failed",
        "cancelled": "Cancelled",
        "batch_done": "Batch finished",
        "cancelling": "Cancellation requested…",
        "folder_error": "The output folder could not be created or accessed",
    },
}

_FORMATS = (
    ("PNG (.png)", "png"),
    ("JPEG (.jpg)", "jpg"),
    ("WEBP (.webp)", "webp"),
    ("BMP (.bmp)", "bmp"),
    ("TIFF (.tiff)", "tiff"),
)
_INPUT_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


class MainWindow(QMainWindow):
    """Queue, configure and run raster conversions with a responsive GUI."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        *,
        job_manager: JobManager | None = None,
        conversion_service: ConversionService | None = None,
    ) -> None:
        super().__init__()
        self.settings = settings or AppSettings()
        self._labels = _TRANSLATIONS[self.settings.language]
        application = QApplication.instance()
        if application is not None:
            apply_theme(application, self.settings.theme)
        self.job_manager = job_manager or JobManager()
        self.conversion_service = (
            conversion_service
            if conversion_service is not None
            else ConversionService(create_default_engine_registry())
        )
        self._active_jobs: list[str] = []
        self._job_items: dict[str, QListWidgetItem] = {}
        self._active_worker: ImageConversionBatchWorker | None = None
        # One conversion worker at a time across both tabs. PDF rendering can
        # use substantial memory; sharing a single-thread pool avoids competing
        # image/PDF batches and reduces peak memory pressure.
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(1)
        self.setAcceptDrops(True)

        self.setWindowTitle(APP_SHORT_NAME)
        if APP_ICON_PATH.is_file():
            self.setWindowIcon(QIcon(str(APP_ICON_PATH)))
        self.setMinimumSize(900, 680)

        central = QWidget(self)
        layout = QVBoxLayout(central)
        central.setObjectName("centralWidget")
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(14)

        self.title_label = QLabel(APP_DISPLAY_NAME)
        self.title_label.setObjectName("appTitle")
        self.title_label.setAccessibleName(APP_DISPLAY_NAME)

        self.subtitle_label = QLabel(self._labels["subtitle"])
        self.subtitle_label.setObjectName("appSubtitle")

        header = QHBoxLayout()
        heading = QVBoxLayout()
        heading.setSpacing(3)
        heading.addWidget(self.title_label)
        heading.addWidget(self.subtitle_label)
        header.addLayout(heading, 1)
        theme_controls = QVBoxLayout()
        theme_controls.setSpacing(4)
        theme_label = QLabel(self._labels["theme"])
        self.theme_combo = QComboBox()
        self.theme_combo.setAccessibleName(self._labels["theme"])
        self.theme_combo.addItem(self._labels["theme_system"], "system")
        self.theme_combo.addItem(self._labels["theme_light"], "light")
        self.theme_combo.addItem(self._labels["theme_dark"], "dark")
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(self.settings.theme)))
        self.theme_combo.setMinimumWidth(140)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        self.reduce_motion_checkbox = QCheckBox(self._labels["reduce_motion"])
        self.reduce_motion_checkbox.setAccessibleName(self._labels["reduce_motion"])
        self.reduce_motion_checkbox.setToolTip(
            "Turn off interface transitions and progress animation."
            if self.settings.language == "en"
            else "စာမျက်နှာကူးပြောင်းမှုနှင့် Progress animation များကို ပိတ်ထားမည်။"
        )
        self.reduce_motion_checkbox.setChecked(self.settings.reduce_motion)
        theme_controls.addWidget(theme_label)
        theme_controls.addWidget(self.theme_combo)
        theme_controls.addWidget(self.reduce_motion_checkbox)
        header.addLayout(theme_controls)
        layout.addLayout(header)

        file_actions = QHBoxLayout()
        self.add_files_button = QPushButton(self._labels["add_files"])
        self.remove_button = QPushButton(self._labels["remove"])
        self.clear_button = QPushButton(self._labels["clear"])
        for button in (self.add_files_button, self.remove_button, self.clear_button):
            button.setMinimumHeight(38)
            file_actions.addWidget(button)
        self.add_files_button.clicked.connect(self._choose_files)
        self.remove_button.clicked.connect(self._remove_selected)
        self.clear_button.clicked.connect(self._clear_queue)

        self.file_list = QListWidget()
        self.file_list.setAccessibleName("Image conversion queue")
        self.file_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.file_list.setMinimumHeight(190)

        self.empty_label = QLabel(self._labels["empty"])
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setObjectName("emptyState")

        options_group = QGroupBox(self._labels["format"])
        options = QFormLayout(options_group)

        output_row = QHBoxLayout()
        default_output = self.settings.output_directory or str(
            Path.home() / "Pictures" / "IUC"
        )
        self.output_directory_edit = QLineEdit(default_output)
        self.output_directory_edit.setAccessibleName(self._labels["output"])
        self.browse_output_button = QPushButton(self._labels["browse"])
        output_row.addWidget(self.output_directory_edit, 1)
        output_row.addWidget(self.browse_output_button)
        self.browse_output_button.clicked.connect(self._choose_output_directory)
        options.addRow(self._labels["output"], output_row)

        self.output_format_combo = QComboBox()
        for label, extension in _FORMATS:
            self.output_format_combo.addItem(label, extension)
        options.addRow(self._labels["format"], self.output_format_combo)

        self.quality_spin = QSpinBox()
        self.quality_spin.setRange(1, 100)
        self.quality_spin.setValue(90)
        options.addRow(self._labels["quality"], self.quality_spin)

        self.background_edit = QLineEdit("#FFFFFF")
        self.background_edit.setMaxLength(7)
        options.addRow(self._labels["background"], self.background_edit)

        self.lossless_checkbox = QCheckBox(self._labels["lossless"])
        options.addRow("", self.lossless_checkbox)

        self.select_frame_checkbox = QCheckBox(self._labels["select_frame"])
        self.frame_index_spin = QSpinBox()
        self.frame_index_spin.setRange(0, 999999)
        self.frame_index_spin.setEnabled(False)
        options.addRow(self._labels["select_frame"], self.select_frame_checkbox)
        options.addRow(self._labels["frame"], self.frame_index_spin)

        self.output_format_combo.currentIndexChanged.connect(
            self._sync_option_visibility
        )
        self.select_frame_checkbox.toggled.connect(
            self.frame_index_spin.setEnabled
        )

        conversion_actions = QHBoxLayout()
        self.start_button = QPushButton(self._labels["start"])
        self.start_button.setObjectName("primaryButton")
        self.cancel_button = QPushButton(self._labels["cancel"])
        self.start_button.setMinimumHeight(44)
        self.cancel_button.setMinimumHeight(44)
        self.cancel_button.setEnabled(False)
        conversion_actions.addWidget(self.start_button, 2)
        conversion_actions.addWidget(self.cancel_button, 1)
        self.start_button.clicked.connect(self._start_conversion)
        self.cancel_button.clicked.connect(self._cancel_batch)

        self.progress_bar = AnimatedProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.set_reduced_motion(self.settings.reduce_motion)
        self.progress_bar.setAccessibleName("Batch conversion progress")
        self.progress_label = QLabel(self._labels["ready"])
        self.progress_label.setObjectName("conversionStatus")

        layout.addLayout(file_actions)
        layout.addWidget(self.file_list, 1)
        layout.addWidget(self.empty_label)
        layout.addWidget(options_group)
        layout.addLayout(conversion_actions)
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.progress_label)

        self.tab_widget = AnimatedTabWidget()
        self.tab_widget.set_reduced_motion(self.settings.reduce_motion)
        self.tab_widget.setDocumentMode(True)
        self.tab_widget.setAccessibleName("Infinity Universal Converter workspace")
        self.tab_widget.tabBar().setMovable(False)
        self.tab_widget.tabBar().setExpanding(False)
        self.tab_widget.tabBar().setUsesScrollButtons(True)
        self.tab_widget.tabBar().setElideMode(Qt.TextElideMode.ElideRight)
        self.tab_widget.addTab(
            central,
            "Image Converter" if self.settings.language == "en" else "ပုံဖိုင်ပြောင်းစနစ်",
        )
        self.pdf_tools_panel = PdfToolsPanel(
            self.settings,
            self.job_manager,
            self.conversion_service,
            self._thread_pool,
        )
        self.tab_widget.addTab(self.pdf_tools_panel, "PDF Tools")
        self.office_tools_panel = OfficeToolsPanel(
            self.settings,
            self.job_manager,
            self.conversion_service,
            self._thread_pool,
        )
        self.tab_widget.addTab(
            self.office_tools_panel,
            "Office Tools" if self.settings.language == "en" else "Office ဖိုင်များ",
        )
        self.ocr_tools_panel = OCRToolsPanel(
            self.settings,
            self.job_manager,
            self.conversion_service,
            self._thread_pool,
        )
        self.tab_widget.addTab(
            self.ocr_tools_panel,
            "OCR Tools" if self.settings.language == "en" else "OCR ဖတ်ရှုခြင်း",
        )
        self.history_panel = JobHistoryPanel(
            self.settings,
            self.job_manager,
        )
        self.tab_widget.addTab(
            self.history_panel,
            "History" if self.settings.language == "en" else "မှတ်တမ်း",
        )
        self.tab_widget.currentChanged.connect(self._on_tab_changed)
        self.setCentralWidget(self.tab_widget)
        self.reduce_motion_checkbox.toggled.connect(self._on_reduce_motion_changed)
        self._on_reduce_motion_changed(self.settings.reduce_motion)
        self._workspace_shortcuts: dict[str, QShortcut] = {}
        self._configure_tab_accessibility()
        self._install_workspace_shortcuts()

        help_menu = self.menuBar().addMenu(
            "Help" if self.settings.language == "en" else "အကူအညီ"
        )
        self.open_licenses_action = help_menu.addAction(
            "Open Source Licenses"
            if self.settings.language == "en"
            else "Open Source Licenses နှင့် အသိပေးချက်များ"
        )
        self.open_licenses_action.triggered.connect(self._show_license_dialog)

        self.statusBar().showMessage(self._labels["ready"])
        self.statusBar().showMessage(
            "Qt / PySide6 LGPLv3 • Help > Open Source Licenses"
            if self.settings.language == "en"
            else "Qt / PySide6 ကို LGPLv3 ဖြင့် အသုံးပြုထားသည် • Help > Open Source Licenses",
            30000,
        )
        if application is not None and application.property("iucBundledFontLoadError"):
            self.statusBar().showMessage(self._labels["font_warning"], 30000)
        self._sync_option_visibility()
        self._update_empty_state()
        self._update_queue_controls()

    def _show_license_dialog(self) -> None:
        """Show the proprietary application license and third-party notices."""
        dialog = LicenseDialog(self)
        dialog.exec()

    def _on_theme_changed(self, _index: int) -> None:
        theme = str(self.theme_combo.currentData() or "system")
        self.settings.theme = theme
        application = QApplication.instance()
        if application is not None:
            apply_theme(application, theme)

    def _on_reduce_motion_changed(self, enabled: bool) -> None:
        self.settings.reduce_motion = bool(enabled)
        self.tab_widget.set_reduced_motion(enabled)
        progress_bars = (
            self.progress_bar,
            self.pdf_tools_panel.progress_bar,
            self.office_tools_panel.progress_bar,
            self.ocr_tools_panel.progress_bar,
        )
        for progress_bar in progress_bars:
            progress_bar.set_reduced_motion(enabled)

    def _on_tab_changed(self, index: int) -> None:
        if self.tab_widget.widget(index) is self.history_panel:
            self.history_panel.refresh()

    def _configure_tab_accessibility(self) -> None:
        """Describe each workspace page and expose its keyboard navigation key."""
        descriptions = (
            ("Image conversion workspace", "Ctrl+1"),
            ("PDF tools: render, merge, split and optimize", "Ctrl+2"),
            ("Office structural text extraction", "Ctrl+3"),
            ("Offline English and Myanmar OCR", "Ctrl+4"),
            ("Local conversion history and retention", "Ctrl+5"),
        )
        for index, (description, shortcut) in enumerate(descriptions):
            self.tab_widget.setTabToolTip(
                index,
                f"{description} · {shortcut} · Ctrl+K for commands",
            )
            self.tab_widget.setTabWhatsThis(index, description)
            self.tab_widget.widget(index).setAccessibleName(description)

    def _register_workspace_shortcut(
        self,
        sequence: str,
        callback,
        description: str,
    ) -> None:
        shortcut = QShortcut(QKeySequence(sequence), self)
        shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        shortcut.setWhatsThis(description)
        shortcut.activated.connect(callback)
        self._workspace_shortcuts[sequence] = shortcut

    def _install_workspace_shortcuts(self) -> None:
        """Install predictable keyboard navigation and common workspace actions."""
        for index in range(self.tab_widget.count()):
            self._register_workspace_shortcut(
                f"Ctrl+{index + 1}",
                lambda page=index: self.tab_widget.setCurrentIndex(page),
                f"Switch to workspace page {index + 1}",
            )
        self._register_workspace_shortcut(
            "Ctrl+K",
            self._open_command_palette,
            "Open the command palette",
        )
        self._register_workspace_shortcut(
            "Ctrl+O",
            self._choose_files_for_current_tab,
            "Add files to the current converter",
        )
        self._register_workspace_shortcut(
            "Ctrl+Return",
            self._run_current_tab,
            "Start the current conversion workflow",
        )
        self._register_workspace_shortcut(
            "Ctrl+Enter",
            self._run_current_tab,
            "Start the current conversion workflow",
        )
        self._register_workspace_shortcut(
            "Ctrl+Shift+X",
            self._cancel_current_tab,
            "Cancel the active conversion workflow",
        )
        self._register_workspace_shortcut(
            "F5",
            self.history_panel.refresh,
            "Refresh conversion history",
        )

    def _choose_files_for_tab(self, index: int) -> None:
        self.tab_widget.setCurrentIndex(index)
        handlers = (
            self._choose_files,
            self.pdf_tools_panel._choose_files,
            self.office_tools_panel._choose_files,
            self.ocr_tools_panel._choose_files,
        )
        if 0 <= index < len(handlers):
            handlers[index]()
        elif index == 4:
            self.history_panel.refresh()

    def _choose_files_for_current_tab(self) -> None:
        self._choose_files_for_tab(self.tab_widget.currentIndex())

    def _run_current_tab(self) -> None:
        handlers = (
            self._start_conversion,
            self.pdf_tools_panel._start,
            self.office_tools_panel._start,
            self.ocr_tools_panel._start,
            self.history_panel.refresh,
        )
        index = self.tab_widget.currentIndex()
        if 0 <= index < len(handlers):
            handlers[index]()

    def _cancel_current_tab(self) -> None:
        handlers = (
            self._cancel_batch,
            self.pdf_tools_panel.cancel_active_jobs,
            self.office_tools_panel.cancel_active_jobs,
            self.ocr_tools_panel.cancel_active_jobs,
            None,
        )
        index = self.tab_widget.currentIndex()
        if 0 <= index < len(handlers) and handlers[index] is not None:
            handlers[index]()

    def _build_palette_commands(self) -> tuple[PaletteCommand, ...]:
        """Build searchable commands for navigation, conversion and preferences."""
        labels = (
            ("Image Converter", "ပုံဖိုင်ပြောင်းစနစ်"),
            ("PDF Tools", "PDF Tools"),
            ("Office Tools", "Office ဖိုင်များ"),
            ("OCR Tools", "OCR ဖတ်ရှုခြင်း"),
            ("History", "မှတ်တမ်း"),
        )
        commands: list[PaletteCommand] = []
        for index, (english, myanmar) in enumerate(labels):
            commands.append(
                PaletteCommand(
                    title=english if self.settings.language == "en" else myanmar,
                    description="Go to workspace page",
                    shortcut=f"Ctrl+{index + 1}",
                    callback=lambda page=index: self.tab_widget.setCurrentIndex(page),
                    category="Navigate",
                )
            )

        file_actions = (
            ("Add images", "ပုံဖိုင်များထည့်ရန်", 0, "Ctrl+O"),
            ("Add PDF files", "PDF ဖိုင်များထည့်ရန်", 1, ""),
            ("Add Office documents", "Office ဖိုင်များထည့်ရန်", 2, ""),
            ("Add OCR images", "OCR ပုံဖိုင်များထည့်ရန်", 3, ""),
        )
        for english, myanmar, index, shortcut in file_actions:
            commands.append(
                PaletteCommand(
                    title=english if self.settings.language == "en" else myanmar,
                    description="Choose input files for this workflow",
                    shortcut=shortcut,
                    callback=lambda page=index: self._choose_files_for_tab(page),
                    category="Files",
                )
            )

        commands.extend(
            (
                PaletteCommand(
                    title="Start current workflow" if self.settings.language == "en" else "လက်ရှိလုပ်ငန်းစဉ် စတင်ရန်",
                    description="Run the selected converter or refresh History",
                    shortcut="Ctrl+Enter",
                    callback=self._run_current_tab,
                    category="Convert",
                ),
                PaletteCommand(
                    title="Cancel current workflow" if self.settings.language == "en" else "လက်ရှိလုပ်ငန်းစဉ် ပယ်ဖျက်ရန်",
                    description="Request safe cancellation of the active job",
                    shortcut="Ctrl+Shift+X",
                    callback=self._cancel_current_tab,
                    category="Convert",
                ),
            )
        )
        for theme, english, myanmar in (
            ("system", "Follow system theme", "စနစ်အတိုင်း"),
            ("light", "Use light theme", "အလင်းရောင်"),
            ("dark", "Use dark theme", "အမှောင်"),
        ):
            commands.append(
                PaletteCommand(
                    title=english if self.settings.language == "en" else myanmar,
                    description="Change application appearance",
                    shortcut="",
                    callback=lambda value=theme: self.theme_combo.setCurrentIndex(
                        self.theme_combo.findData(value)
                    ),
                    category="Appearance",
                )
            )
        commands.append(
            PaletteCommand(
                title="Refresh history" if self.settings.language == "en" else "မှတ်တမ်း ပြန်ဖတ်ရန်",
                description="Reload locally stored job metadata",
                shortcut="F5",
                callback=self.history_panel.refresh,
                category="History",
            )
        )
        return tuple(commands)

    def _open_command_palette(self) -> None:
        dialog = CommandPalette(
            self._build_palette_commands(),
            self,
            language=self.settings.language,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            command = dialog.selected_command
            if command is not None:
                command.callback()

    def _add_input_files(self, file_names: list[str] | tuple[str, ...]) -> int:
        existing = {
            str(
                Path(
                    self.file_list.item(index).data(Qt.ItemDataRole.UserRole)
                ).resolve(strict=False)
            )
            for index in range(self.file_list.count())
        }
        added = 0
        rejected: list[str] = []
        for file_name in file_names:
            path = Path(file_name).expanduser()
            if path.suffix.lower() not in _INPUT_EXTENSIONS or not path.is_file():
                rejected.append(path.name)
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
        self._update_queue_controls()
        if rejected:
            self.statusBar().showMessage(
                f"{self._labels['unsupported']}: {', '.join(rejected[:3])}",
                7000,
            )
        return added

    def _choose_files(self) -> None:
        selected, _ = QFileDialog.getOpenFileNames(
            self,
            self._labels["dialog_files"],
            "",
            "Supported images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)",
        )
        self._add_input_files(selected)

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
        self._update_queue_controls()

    def _clear_queue(self) -> None:
        self.file_list.clear()
        self._update_empty_state()
        self._update_queue_controls()

    def _update_empty_state(self) -> None:
        self.empty_label.setVisible(self.file_list.count() == 0)

    def _update_queue_controls(self) -> None:
        has_files = self.file_list.count() > 0
        busy = self._active_worker is not None
        self.remove_button.setEnabled(has_files and not busy)
        self.clear_button.setEnabled(has_files and not busy)
        self.start_button.setEnabled(has_files and not busy)
        self.add_files_button.setEnabled(not busy)
        self.browse_output_button.setEnabled(not busy)
        self.output_directory_edit.setEnabled(not busy)
        self.output_format_combo.setEnabled(not busy)
        self.quality_spin.setEnabled(
            not busy and self.output_format_combo.currentData() in {"jpg", "webp"}
        )
        self.background_edit.setEnabled(
            not busy and self.output_format_combo.currentData() in {"jpg", "bmp"}
        )
        self.lossless_checkbox.setEnabled(
            not busy and self.output_format_combo.currentData() == "webp"
        )
        self.select_frame_checkbox.setEnabled(not busy)
        self.frame_index_spin.setEnabled(
            not busy and self.select_frame_checkbox.isChecked()
        )

    def _sync_option_visibility(self) -> None:
        output_format = self.output_format_combo.currentData()
        self.quality_spin.setEnabled(output_format in {"jpg", "webp"})
        self.background_edit.setEnabled(output_format in {"jpg", "bmp"})
        self.lossless_checkbox.setEnabled(output_format == "webp")
        if output_format != "webp":
            self.lossless_checkbox.setChecked(False)

    def _conversion_options(self) -> dict[str, object]:
        output_format = self.output_format_combo.currentData()
        options: dict[str, object] = {}
        if output_format in {"jpg", "webp"}:
            options["quality"] = self.quality_spin.value()
        if output_format in {"jpg", "bmp"}:
            options["background"] = self.background_edit.text().strip()
        if output_format == "webp":
            options["lossless"] = self.lossless_checkbox.isChecked()
        if self.select_frame_checkbox.isChecked():
            options["frame_index"] = self.frame_index_spin.value()
        return options

    @staticmethod
    def _unique_output_path(
        source: Path,
        output_directory: Path,
        extension: str,
        reserved: set[Path],
    ) -> Path:
        stem = source.stem
        if extension == source.suffix.lower().lstrip("."):
            stem = f"{stem}_converted"
        candidate = output_directory / f"{stem}.{extension}"
        number = 1
        while candidate.exists() or candidate in reserved:
            candidate = output_directory / f"{stem}_{number}.{extension}"
            number += 1
        reserved.add(candidate)
        return candidate

    def _build_jobs(self) -> tuple[ConversionJob, ...]:
        if self.file_list.count() > MAX_BATCH_FILES:
            raise ValueError(self._labels["too_many"])

        output_directory = Path(
            self.output_directory_edit.text()
        ).expanduser()
        if not output_directory.is_absolute():
            raise ValueError("Output folder must be an absolute path")
        output_directory.mkdir(parents=True, exist_ok=True)
        if not output_directory.is_dir():
            raise ValueError(self._labels["folder_error"])

        extension = str(self.output_format_combo.currentData())
        options = self._conversion_options()
        reserved: set[Path] = set()
        jobs: list[ConversionJob] = []
        for index in range(self.file_list.count()):
            item = self.file_list.item(index)
            source = Path(item.data(Qt.ItemDataRole.UserRole)).expanduser()
            destination = self._unique_output_path(
                source, output_directory, extension, reserved
            )
            jobs.append(
                self.job_manager.create_job(
                    source,
                    destination,
                    options=options,
                )
            )
        self.settings.output_directory = str(output_directory)
        return tuple(jobs)

    def _start_conversion(self) -> None:
        if self._active_worker is not None:
            return
        if self.file_list.count() == 0:
            QMessageBox.information(
                self, APP_SHORT_NAME, self._labels["no_files"]
            )
            return
        try:
            jobs = self._build_jobs()
        except (OSError, ValueError) as exc:
            QMessageBox.warning(
                self,
                APP_SHORT_NAME,
                f"{self._labels['folder_error']}: {exc}",
            )
            return

        self._active_jobs = [job.job_id for job in jobs]
        self._job_items.clear()
        for job in jobs:
            item = self._find_item_for_path(job.input_path)
            if item is not None:
                self._job_items[job.job_id] = item
                item.setText(f"Queued · {job.input_path.name}")

        worker = ImageConversionBatchWorker(
            jobs,
            self.job_manager,
            self.conversion_service,
        )
        worker.signals.job_started.connect(self._on_job_started)
        worker.signals.job_succeeded.connect(self._on_job_succeeded)
        worker.signals.job_failed.connect(self._on_job_failed)
        worker.signals.job_cancelled.connect(self._on_job_cancelled)
        worker.signals.batch_progress.connect(self._on_batch_progress)
        worker.signals.batch_finished.connect(self._on_batch_finished)
        self._active_worker = worker
        self.progress_bar.setValue(0)
        self.progress_label.setText(self._labels["started"])
        self.cancel_button.setEnabled(True)
        self._update_queue_controls()
        self._thread_pool.start(worker)

    def _find_item_for_path(self, path: Path) -> QListWidgetItem | None:
        expected = str(path.resolve(strict=False))
        for index in range(self.file_list.count()):
            item = self.file_list.item(index)
            stored = Path(item.data(Qt.ItemDataRole.UserRole))
            if str(stored.resolve(strict=False)) == expected:
                return item
        return None

    def _on_job_started(self, job_id: str) -> None:
        job = self.job_manager.get_job(job_id)
        item = self._job_items.get(job_id)
        if item is not None:
            item.setText(f"Converting · {job.input_path.name}")
        self.progress_label.setText(f"Converting: {job.input_path.name}")

    def _on_job_succeeded(self, job_id: str, output_path: str) -> None:
        item = self._job_items.get(job_id)
        if item is not None:
            job = self.job_manager.get_job(job_id)
            item.setText(f"Completed · {Path(output_path).name}")
            item.setToolTip(
                f"Input: {job.input_path}\nOutput: {output_path}"
            )

    def _on_job_failed(self, job_id: str, error_message: str) -> None:
        item = self._job_items.get(job_id)
        if item is not None:
            job = self.job_manager.get_job(job_id)
            item.setText(f"Failed · {job.input_path.name}")
            item.setToolTip(error_message)
        self.progress_label.setText(
            f"{self._labels['failed']}: {error_message}"
        )

    def _on_job_cancelled(self, job_id: str) -> None:
        item = self._job_items.get(job_id)
        if item is not None:
            job = self.job_manager.get_job(job_id)
            item.setText(f"Cancelled · {job.input_path.name}")
        self.progress_label.setText(self._labels["cancelled"])

    def _on_batch_progress(self, completed: int, total: int) -> None:
        percentage = int(completed * 100 / total) if total else 0
        self.progress_bar.set_animated_value(percentage)
        self.progress_label.setText(
            f"{completed}/{total} • {self._labels['processed']}"
        )

    def _on_batch_finished(self) -> None:
        self._active_worker = None
        self._active_jobs = []
        self.cancel_button.setEnabled(False)
        self._update_queue_controls()
        self.progress_label.setText(self._labels["batch_done"])
        self.statusBar().showMessage(self._labels["batch_done"], 6000)

    def _cancel_batch(self) -> None:
        if self._active_worker is None:
            return
        for job_id in self._active_jobs:
            self.job_manager.get_cancellation_token(job_id).request_cancel()
        self.cancel_button.setEnabled(False)
        self.progress_label.setText(self._labels["cancelling"])

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() and any(
            url.isLocalFile() for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        files = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        self._add_input_files(files)
        event.acceptProposedAction()

    def closeEvent(self, event) -> None:
        for job_id in self._active_jobs:
            self.job_manager.get_cancellation_token(job_id).request_cancel()
        self.pdf_tools_panel.cancel_active_jobs()
        super().closeEvent(event)
