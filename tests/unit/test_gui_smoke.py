import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

from app.core.settings import AppSettings
from app.core.identity import APP_DISPLAY_NAME, APP_ICON_PATH, APP_SHORT_NAME
from app.ui.application import create_application
from app.ui.main_window import MainWindow
from app.ui.theme import AnimatedProgressBar


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_main_window_uses_myanmar_default_and_has_file_picker(qapp):
    window = MainWindow(AppSettings())
    try:
        assert window.windowTitle() == APP_SHORT_NAME
        assert window.title_label.text() == APP_DISPLAY_NAME
        assert window.title_label.accessibleName() == APP_DISPLAY_NAME
        assert APP_ICON_PATH.is_file()
        assert not window.windowIcon().isNull()
        app = create_application([])
        assert app.applicationName() == APP_SHORT_NAME
        assert app.applicationDisplayName() == APP_DISPLAY_NAME
        assert window.add_files_button.text() == "ပုံဖိုင်များထည့်ရန်"
        assert window.file_list.count() == 0
        assert not window.empty_label.isHidden()
    finally:
        window.close()



def test_image_conversion_controls_are_available(qapp, tmp_path):
    window = MainWindow(AppSettings(output_directory=str(tmp_path)))
    image_path = tmp_path / "one.png"
    image_path.write_bytes(b"not decoded by the queue control test")
    try:
        assert window.output_format_combo.count() == 5
        assert window.output_format_combo.currentData() == "png"
        assert window.start_button.text() == "ပြောင်းလဲရန် စတင်မည်"
        assert not window.cancel_button.isEnabled()
        assert window.file_list.count() == 0
        assert window._add_input_files([str(image_path)]) == 1
        assert window.file_list.count() == 1
        assert window._add_input_files([str(image_path)]) == 0
        assert window._add_input_files([str(tmp_path / "not-a-pdf.pdf")]) == 0

        window.output_format_combo.setCurrentIndex(1)
        assert window.quality_spin.isEnabled()
        assert window.background_edit.isEnabled()
        options = window._conversion_options()
        assert options["quality"] == 90
        assert options["background"] == "#FFFFFF"

        window.output_format_combo.setCurrentIndex(2)
        assert window.lossless_checkbox.isEnabled()
    finally:
        window.close()


def test_main_window_builds_unique_non_overwriting_batch_outputs(qapp, tmp_path):
    window = MainWindow(AppSettings(output_directory=str(tmp_path / "out")))
    source_a = tmp_path / "first.png"
    source_b = tmp_path / "second.png"
    source_a.write_bytes(b"not decoded by the job planning test")
    source_b.write_bytes(b"not decoded by the job planning test")
    try:
        window._add_input_files([str(source_a), str(source_b)])
        jobs = window._build_jobs()
        assert len(jobs) == 2
        assert jobs[0].output_path != jobs[1].output_path
        assert all(job.output_path.parent == tmp_path / "out" for job in jobs)
        assert all(job.output_path.suffix == ".png" for job in jobs)
        assert all(not job.options for job in jobs)
    finally:
        window.close()



def test_main_window_rejects_image_batches_above_shared_limit(qapp, tmp_path):
    window = MainWindow(
        AppSettings(language="en", output_directory=str(tmp_path / "out"))
    )
    paths = []
    for index in range(52):
        path = tmp_path / f"image-{index:02d}.png"
        path.write_bytes(b"queued but not decoded")
        paths.append(str(path))

    try:
        assert window._add_input_files(paths) == 52
        with pytest.raises(ValueError, match="at most 51"):
            window._build_jobs()
        assert window.job_manager.list_jobs() == ()
    finally:
        window.close()


def test_main_window_runs_real_image_conversion_in_background(qapp, tmp_path):
    pil_image = pytest.importorskip("PIL.Image")
    source = tmp_path / "real-source.png"
    output_directory = tmp_path / "real-output"
    image = pil_image.new("RGB", (24, 16), (25, 120, 210))
    image.save(source, format="PNG")
    image.close()

    window = MainWindow(
        AppSettings(output_directory=str(output_directory))
    )
    try:
        assert window._add_input_files([str(source)]) == 1
        window.output_format_combo.setCurrentIndex(1)
        window._start_conversion()

        assert window._thread_pool.waitForDone(15000)
        QApplication.processEvents()

        jobs = window.job_manager.list_jobs()
        assert len(jobs) == 1
        assert jobs[0].status.value == "completed"
        assert jobs[0].output_path.is_file()
        assert jobs[0].output_path.suffix == ".jpg"
        assert window.file_list.item(0).text().startswith("Completed")
        assert window._active_worker is None

        with pil_image.open(jobs[0].output_path) as converted:
            assert converted.format == "JPEG"
            assert converted.size == (24, 16)
        assert source.is_file()
    finally:
        window.close()



def test_main_window_exposes_pdf_tools_tab(qapp, tmp_path):
    window = MainWindow(
        AppSettings(language="en", output_directory=str(tmp_path))
    )
    try:
        assert window.tab_widget.count() == 5
        assert window.tab_widget.widget(1) is window.pdf_tools_panel
        assert window.tab_widget.tabText(1) == "PDF Tools"
        assert window.tab_widget.widget(2) is window.office_tools_panel
        assert window.tab_widget.tabText(2) == "Office Tools"
        assert window.tab_widget.widget(3) is window.ocr_tools_panel
        assert window.tab_widget.tabText(3) == "OCR Tools"
        assert window.tab_widget.widget(4) is window.history_panel
        assert window.tab_widget.tabText(4) == "History"
        assert window.pdf_tools_panel.operation_combo.count() == 7
        assert window.office_tools_panel.output_format_combo.count() == 0
    finally:
        window.close()



def test_main_window_uses_one_shared_background_conversion_slot(qapp, tmp_path):
    window = MainWindow(AppSettings(language="en", output_directory=str(tmp_path)))
    try:
        assert window._thread_pool.maxThreadCount() == 1
        assert window.pdf_tools_panel.thread_pool is window._thread_pool
        assert window.office_tools_panel.thread_pool is window._thread_pool
        assert window.ocr_tools_panel.thread_pool is window._thread_pool
    finally:
        window.close()


def test_main_window_theme_selector_updates_application_theme(qapp, tmp_path):
    settings = AppSettings(language="en", theme="system", output_directory=str(tmp_path))
    window = MainWindow(settings)
    try:
        assert window.theme_combo.currentData() == "system"
        window.theme_combo.setCurrentIndex(window.theme_combo.findData("dark"))
        assert settings.theme == "dark"
        assert "#0B1220" in qapp.styleSheet()
        window.theme_combo.setCurrentIndex(window.theme_combo.findData("light"))
        assert settings.theme == "light"
        assert "#F3F6FC" in qapp.styleSheet()
    finally:
        window.close()


def test_conversion_progress_bar_uses_interruptible_animation(qapp):
    progress = AnimatedProgressBar()
    progress.setRange(0, 100)
    progress.set_animated_value(75)
    assert progress._value_animation.endValue() == 75
    progress._value_animation.stop()
