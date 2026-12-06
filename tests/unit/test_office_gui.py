"""GUI and real background worker tests for Office text extraction."""
from __future__ import annotations

import os
import zipfile
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from app.core.settings import AppSettings
from app.engines.builtin import create_default_engine_registry
from app.jobs import JobManager
from app.services.conversion_service import ConversionService
from app.ui.office_panel import OfficeToolsPanel


def _write_docx(path: Path, text: str = "Office GUI test document") -> Path:
    content_types = """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""
    package_rels = """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rIdOffice" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""
    document = f"""<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>"""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", package_rels)
        archive.writestr("word/document.xml", document)
    return path


def _write_xlsx(path: Path) -> Path:
    content_types = """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
</Types>"""
    package_rels = """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rIdOffice" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""
    workbook = """<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets><sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>"""
    relationships = """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
<Relationship Id="rIdStrings" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>
</Relationships>"""
    sheet = """<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<sheetData><row r="1"><c r="A1" t="s"><v>0</v></c></row>
<row r="2"><c r="A2" t="inlineStr"><is><t>မြန်မာစာ</t></is></c></row></sheetData></worksheet>"""
    shared = """<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<si><t>Column</t></si></sst>"""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", package_rels)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", relationships)
        archive.writestr("xl/worksheets/sheet1.xml", sheet)
        archive.writestr("xl/sharedStrings.xml", shared)
    return path


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _panel(tmp_path: Path) -> OfficeToolsPanel:
    settings = AppSettings(language="en", output_directory=str(tmp_path / "out"))
    manager = JobManager()
    service = ConversionService(create_default_engine_registry())
    return OfficeToolsPanel(settings, manager, service, QThreadPool())


def test_office_panel_exposes_format_specific_output_choices(qapp, tmp_path):
    docx = _write_docx(tmp_path / "document.docx")
    panel = _panel(tmp_path)
    try:
        assert panel._add_files([str(docx)]) == 1
        assert [panel.output_format_combo.itemData(i) for i in range(panel.output_format_combo.count())] == [
            "txt", "md"
        ]
        panel.output_format_combo.setCurrentIndex(1)
        jobs = panel._build_jobs()
        assert len(jobs) == 1
        assert jobs[0].output_path.suffix == ".md"
        assert jobs[0].options == {}
    finally:
        panel.close()


def test_office_panel_rejects_mixed_format_batches(qapp, tmp_path):
    docx = _write_docx(tmp_path / "document.docx")
    xlsx = _write_xlsx(tmp_path / "workbook.xlsx")
    panel = _panel(tmp_path)
    try:
        panel._add_files([str(docx), str(xlsx)])
        with pytest.raises(ValueError, match="one Office format"):
            panel._build_jobs()
    finally:
        panel.close()


def test_office_panel_passes_worksheet_name_to_conversion_job(qapp, tmp_path):
    source = _write_xlsx(tmp_path / "workbook.xlsx")
    panel = _panel(tmp_path)
    try:
        panel._add_files([str(source)])
        panel.output_format_combo.setCurrentIndex(0)
        panel.sheet_name_edit.setText("Data")
        job = panel._build_jobs()[0]
        assert job.options == {"sheet_name": "Data"}
        assert job.output_path.suffix == ".csv"
    finally:
        panel.close()


def test_office_panel_runs_real_docx_extraction_in_background(qapp, tmp_path):
    source = _write_docx(tmp_path / "source.docx", "မြန်မာစာ and English")
    panel = _panel(tmp_path)
    try:
        panel._add_files([str(source)])
        panel.output_format_combo.setCurrentIndex(1)
        panel._start()

        assert panel.thread_pool.waitForDone(15000)
        QApplication.processEvents()

        jobs = panel.job_manager.list_jobs()
        assert len(jobs) == 1
        assert jobs[0].status.value == "completed"
        assert jobs[0].output_path.is_file()
        assert "မြန်မာစာ and English" in jobs[0].output_path.read_text(encoding="utf-8")
        assert panel.file_list.item(0).text().startswith("Completed")
        assert panel._active_worker is None
    finally:
        panel.close()
