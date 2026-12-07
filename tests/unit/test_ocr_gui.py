"""GUI queue tests for offline image OCR."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("PIL")

from PIL import Image
from PySide6.QtWidgets import QApplication

from app.core.settings import AppSettings
from app.engines.builtin import create_default_engine_registry
from app.jobs import JobManager
from app.services.conversion_service import ConversionService
from app.ui.ocr_panel import OCRToolsPanel
from PySide6.QtCore import QThreadPool


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _image(path: Path) -> Path:
    Image.new("RGB", (32, 24), "white").save(path, format="PNG")
    return path


def _panel(tmp_path: Path) -> OCRToolsPanel:
    settings = AppSettings(
        language="en",
        output_directory=str(tmp_path / "output"),
    )
    return OCRToolsPanel(
        settings,
        JobManager(),
        ConversionService(create_default_engine_registry()),
        QThreadPool(),
    )


@pytest.mark.parametrize(
    ("index", "language"),
    [(0, "eng+mya"), (1, "eng"), (2, "mya")],
)
def test_ocr_panel_creates_language_specific_jobs(qapp, tmp_path, index, language):
    source = _image(tmp_path / "source.png")
    panel = _panel(tmp_path)
    try:
        assert panel._add_files([str(source)]) == 1
        panel.language_combo.setCurrentIndex(index)
        jobs = panel._build_jobs()

        assert len(jobs) == 1
        assert jobs[0].input_path == source
        assert jobs[0].output_path.suffix == ".txt"
        assert jobs[0].options == {"operation": "ocr", "languages": language, "psm": 11}
    finally:
        panel.close()


def test_ocr_panel_exposes_additional_page_segmentation_modes(qapp, tmp_path):
    source = _image(tmp_path / "source.png")
    panel = _panel(tmp_path)
    try:
        assert panel.psm_combo.count() == 9
        panel._add_files([str(source)])
        panel.psm_combo.setCurrentIndex(panel.psm_combo.findData(4))
        job = panel._build_jobs()[0]
        assert job.options["psm"] == 4
    finally:
        panel.close()


def test_ocr_panel_can_select_searchable_pdf_output(qapp, tmp_path):
    source = _image(tmp_path / "source.png")
    panel = _panel(tmp_path)
    try:
        panel._add_files([str(source)])
        panel.output_format_combo.setCurrentIndex(1)
        job = panel._build_jobs()[0]
        assert job.output_path.suffix == ".pdf"
        assert job.options == {"operation": "ocr", "languages": "eng+mya", "psm": 11}
    finally:
        panel.close()


def test_ocr_panel_deduplicates_paths_and_ignores_unsupported_files(qapp, tmp_path):
    image = _image(tmp_path / "source.png")
    text_file = tmp_path / "ignored.txt"
    text_file.write_text("not an image", encoding="utf-8")
    panel = _panel(tmp_path)
    try:
        assert panel._add_files([str(image), str(image), str(text_file)]) == 1
        assert panel.file_list.count() == 1
    finally:
        panel.close()


def test_ocr_panel_creates_unique_output_names(qapp, tmp_path):
    first = _image(tmp_path / "same.png")
    second_dir = tmp_path / "second"
    second_dir.mkdir()
    second = _image(second_dir / "same.png")
    panel = _panel(tmp_path)
    try:
        panel._add_files([str(first), str(second)])
        jobs = panel._build_jobs()
        assert len(jobs) == 2
        assert jobs[0].output_path != jobs[1].output_path
        assert [job.output_path.name for job in jobs] == [
            "same.txt",
            "same_1.txt",
        ]
    finally:
        panel.close()


def test_ocr_panel_rejects_batches_above_job_limit(qapp, tmp_path):
    panel = _panel(tmp_path)
    try:
        images = [
            _image(tmp_path / f"image-{index:02d}.png")
            for index in range(52)
        ]
        panel._add_files([str(path) for path in images])
        with pytest.raises(ValueError, match="at most 51"):
            panel._build_jobs()
    finally:
        panel.close()
