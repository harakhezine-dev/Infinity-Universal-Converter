"""GUI and real background integration tests for PDF Tools."""

import os
import zipfile
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("PIL")

from PySide6.QtWidgets import QApplication
from PIL import Image
from pypdf import PdfReader, PdfWriter

from app.core.settings import AppSettings
from app.engines.builtin import create_default_engine_registry
from app.jobs import JobManager
from app.services.conversion_service import ConversionService
from app.ui.pdf_panel import PdfToolsPanel


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def make_pdf(path: Path, pages: int) -> None:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=72, height=72)
    writer.write(path)


def make_image(path: Path, color: str) -> None:
    image = Image.new("RGB", (16, 12), color)
    image.save(path, format="PNG")
    image.close()


def create_panel(tmp_path):
    settings = AppSettings(output_directory=str(tmp_path / "out"))
    manager = JobManager()
    service = ConversionService(create_default_engine_registry())
    from PySide6.QtCore import QThreadPool
    return PdfToolsPanel(settings, manager, service, QThreadPool.globalInstance())


def test_pdf_panel_has_six_tools_and_password_is_ephemeral(qapp, tmp_path):
    first = tmp_path / "one.pdf"
    second = tmp_path / "two.pdf"
    make_pdf(first, 1)
    make_pdf(second, 2)
    panel = create_panel(tmp_path)
    try:
        assert panel.operation_combo.count() == 7
        panel.operation_combo.setCurrentIndex(3)  # Merge
        assert panel._add_files([str(first), str(second)]) == 2
        panel.password_edit.setText("temporary-password")
        jobs, ephemeral = panel._build_jobs()

        assert len(jobs) == 1
        assert jobs[0].additional_input_paths == (second,)
        assert "password" not in jobs[0].options
        assert ephemeral[jobs[0].job_id] == {"password": "temporary-password"}
    finally:
        panel.close()


def test_pdf_panel_builds_render_job_with_explicit_options(qapp, tmp_path):
    source = tmp_path / "source.pdf"
    make_pdf(source, 3)
    panel = create_panel(tmp_path)
    try:
        assert panel._add_files([str(source)]) == 1
        panel.page_start_spin.setValue(2)
        panel.page_end_spin.setValue(3)
        panel.all_pages_checkbox.setChecked(False)
        panel.dpi_spin.setValue(144)
        panel.image_format_combo.setCurrentIndex(1)  # JPEG
        jobs, ephemeral = panel._build_jobs()

        assert len(jobs) == 1
        assert jobs[0].output_path.suffix == ".zip"
        assert jobs[0].options == {
            "operation": "render",
            "dpi": 144,
            "image_format": "jpg",
            "quality": 90,
            "page_start": 2,
            "page_end": 3,
        }
        assert ephemeral == {}
    finally:
        panel.close()


def test_pdf_panel_builds_multi_page_ocr_job_with_ephemeral_password(qapp, tmp_path):
    source = tmp_path / "scanned.pdf"
    make_pdf(source, 3)
    panel = create_panel(tmp_path)
    try:
        panel.operation_combo.setCurrentIndex(6)
        assert panel.psm_combo.currentData() == 11
        assert panel._add_files([str(source)]) == 1
        panel.all_pages_checkbox.setChecked(False)
        panel.page_start_spin.setValue(2)
        panel.page_end_spin.setValue(3)
        panel.dpi_spin.setValue(200)
        panel.ocr_language_combo.setCurrentIndex(1)
        panel.psm_combo.setCurrentIndex(panel.psm_combo.findData(4))
        panel.password_edit.setText("temporary-password")

        jobs, ephemeral = panel._build_jobs()

        assert len(jobs) == 1
        assert jobs[0].output_path.suffix == ".pdf"
        assert jobs[0].output_path.name == "scanned_searchable.pdf"
        assert jobs[0].options == {
            "operation": "ocr_pdf",
            "dpi": 200,
            "languages": "mya",
            "psm": 4,
            "page_start": 2,
            "page_end": 3,
        }
        assert ephemeral[jobs[0].job_id] == {"password": "temporary-password"}
        assert "password" not in jobs[0].options
    finally:
        panel.close()


def test_pdf_panel_runs_real_background_merge(qapp, tmp_path):
    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"
    make_pdf(first, 1)
    make_pdf(second, 2)
    panel = create_panel(tmp_path)
    try:
        panel.operation_combo.setCurrentIndex(3)
        panel._add_files([str(first), str(second)])
        panel._start()

        assert panel.thread_pool.waitForDone(15000)
        QApplication.processEvents()

        jobs = panel.job_manager.list_jobs()
        assert len(jobs) == 1
        assert jobs[0].status.value == "completed"
        assert jobs[0].output_path.is_file()
        assert len(PdfReader(jobs[0].output_path).pages) == 3
        assert panel._active_worker is None
        assert panel.password_edit.text() == ""
    finally:
        panel.close()


def test_pdf_panel_runs_real_background_pdf_render(qapp, tmp_path):
    source = tmp_path / "source.pdf"
    make_pdf(source, 2)
    panel = create_panel(tmp_path)
    try:
        panel.operation_combo.setCurrentIndex(0)
        panel.dpi_spin.setValue(72)
        panel._add_files([str(source)])
        panel._start()

        assert panel.thread_pool.waitForDone(15000)
        QApplication.processEvents()

        job = panel.job_manager.list_jobs()[0]
        assert job.status.value == "completed"
        with zipfile.ZipFile(job.output_path) as archive:
            assert archive.testzip() is None
            assert "page-0001.png" in archive.namelist()
            assert "page-0002.png" in archive.namelist()
    finally:
        panel.close()


def test_pdf_panel_runs_images_to_pdf_background_conversion(qapp, tmp_path):
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    make_image(first, "red")
    make_image(second, "blue")
    panel = create_panel(tmp_path)
    try:
        panel.operation_combo.setCurrentIndex(5)
        panel._add_files([str(first), str(second)])
        panel._start()

        assert panel.thread_pool.waitForDone(15000)
        QApplication.processEvents()

        jobs = panel.job_manager.list_jobs()
        assert len(jobs) == 1
        assert jobs[0].status.value == "completed"
        assert len(PdfReader(jobs[0].output_path).pages) == 2
    finally:
        panel.close()



def test_pdf_panel_displays_real_size_change_for_lossless_optimize(qapp, tmp_path):
    source = tmp_path / "source.pdf"
    make_pdf(source, 1)
    panel = create_panel(tmp_path)
    try:
        panel.operation_combo.setCurrentIndex(4)  # optimize
        panel._add_files([str(source)])
        jobs, ephemeral = panel._build_jobs()
        assert len(jobs) == 1
        output = tmp_path / "optimized.pdf"
        output.write_bytes(b"optimized-pdf-data")
        panel.job_manager.start_job(jobs[0].job_id)
        panel.job_manager.complete_job(jobs[0].job_id)
        from PySide6.QtWidgets import QListWidgetItem
        item = QListWidgetItem(source.name)
        panel.file_list.addItem(item)
        panel._job_items[jobs[0].job_id] = [item]

        panel._on_job_succeeded(jobs[0].job_id, str(output))

        assert item.text().startswith("Optimized")
        assert "Input:" in item.toolTip()
        assert "Output:" in item.toolTip()
        assert "Change:" in item.toolTip()
        assert ephemeral == {}
    finally:
        panel.close()
