"""Security and conversion tests for the built-in OOXML text extraction engine."""
from __future__ import annotations

import os
import stat
import zipfile
from pathlib import Path

import pytest

from app.core.errors import ConversionError, OutputExistsError, UnsupportedConversionError
from app.jobs.errors import JobCancelledError
from app.engines.base import ConversionRequest
from app.engines.builtin import create_default_engine_registry
from app.engines.office import OfficeConversionEngine
from app.engines.office import conversion as office_conversion

_PACKAGE_RELATIONSHIPS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rIdOffice" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="{target}"/>
</Relationships>
"""

_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/{main}" ContentType="{content_type}"/>
</Types>
"""


def _make_package(
    path: Path,
    *,
    main: str,
    content_type: str,
    main_xml: str,
    parts: dict[str, str | bytes] | None = None,
    extra_entries: dict[str, bytes] | None = None,
) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _CONTENT_TYPES.format(
            main=main,
            content_type=content_type,
        ))
        archive.writestr("_rels/.rels", _PACKAGE_RELATIONSHIPS.format(
            target=main,
        ))
        archive.writestr(main, main_xml)
        for name, value in (parts or {}).items():
            archive.writestr(name, value)
        for name, value in (extra_entries or {}).items():
            archive.writestr(name, value)
    return path


def _docx(
    path: Path,
    *,
    document_xml: str | None = None,
    extra_entries: dict[str, bytes] | None = None,
) -> Path:
    document_xml = document_xml or """<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>အဓိကခေါင်းစဉ်</w:t></w:r></w:p>
    <w:p><w:r><w:t>English and မြန်မာစာ</w:t></w:r><w:r><w:tab/><w:t>second cell</w:t></w:r></w:p>
    <w:tbl>
      <w:tr><w:tc><w:p><w:r><w:t>Name</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Amount</w:t></w:r></w:p></w:tc></w:tr>
      <w:tr><w:tc><w:p><w:r><w:t>Aung</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>120</w:t></w:r></w:p></w:tc></w:tr>
    </w:tbl>
  </w:body>
</w:document>
"""
    return _make_package(
        path,
        main="word/document.xml",
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
        main_xml=document_xml,
        extra_entries=extra_entries,
    )


def _pptx(path: Path) -> Path:
    presentation = """<?xml version="1.0" encoding="UTF-8"?>
<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
 xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <p:sldIdLst><p:sldId id="256" r:id="rId1"/><p:sldId id="257" r:id="rId2"/></p:sldIdLst>
</p:presentation>
"""
    relationships = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide2.xml"/>
</Relationships>
"""
    slide1 = """<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
 xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
 <p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Slide one</a:t></a:r></a:p>
 <a:p><a:r><a:t>မြန်မာစာ</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld>
</p:sld>"""
    slide2 = """<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
 xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
 <p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Slide two</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld>
</p:sld>"""
    return _make_package(
        path,
        main="ppt/presentation.xml",
        content_type="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
        main_xml=presentation,
        parts={
            "ppt/_rels/presentation.xml.rels": relationships,
            "ppt/slides/slide1.xml": slide1,
            "ppt/slides/slide2.xml": slide2,
        },
    )


def _xlsx(path: Path, *, two_sheets: bool = False) -> Path:
    workbook = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
 xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="Data" sheetId="1" r:id="rId1"/>
  {second_sheet}</sheets>
</workbook>
""".format(second_sheet='<sheet name="Other" sheetId="2" r:id="rId2"/>' if two_sheets else "")
    rels = """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  {second_relationship}
  <Relationship Id="rIdStrings" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>
</Relationships>
""".format(
        second_relationship=(
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
            if two_sheets else ""
        )
    )
    sheet1 = """<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
 <sheetData>
  <row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>
  <row r="2"><c r="A2" t="inlineStr"><is><t>Aung Myint Mo</t></is></c><c r="B2"><v>-25</v></c></row>
 </sheetData>
</worksheet>"""
    parts: dict[str, str] = {
        "xl/_rels/workbook.xml.rels": rels,
        "xl/worksheets/sheet1.xml": sheet1,
        "xl/sharedStrings.xml": """<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
 <si><t>Name</t></si><si><t>Amount</t></si>
</sst>""",
    }
    if two_sheets:
        parts["xl/worksheets/sheet2.xml"] = """<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
 <sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Second sheet</t></is></c></row></sheetData>
</worksheet>"""
    return _make_package(
        path,
        main="xl/workbook.xml",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
        main_xml=workbook,
        parts=parts,
    )


def _convert(source: Path, target: Path, **options):
    return OfficeConversionEngine().convert(
        ConversionRequest(source, target, options=options)
    )


def test_registry_registers_ooxml_engine_and_exact_pairs():
    registry = create_default_engine_registry()
    assert registry.find("docx", "md").engine_id == "python-ooxml-extract"
    assert registry.find("pptx", "txt").engine_id == "python-ooxml-extract"
    assert registry.find("xlsx", "zip").engine_id == "python-ooxml-extract"
    with pytest.raises(UnsupportedConversionError):
        registry.find("docx", "pdf")


def test_docx_to_markdown_extracts_headings_paragraphs_and_tables(tmp_path):
    source = _docx(tmp_path / "source.docx")
    output = tmp_path / "output.md"

    result = _convert(source, output)

    text = output.read_text(encoding="utf-8")
    assert "# အဓိကခေါင်းစဉ်" in text
    assert "English and မြန်မာစာ" in text
    assert "| Name | Amount |" in text
    assert "| Aung | 120 |" in text
    assert "Text-only DOCX extraction" in text
    assert result.engine_id == "python-ooxml-extract"
    assert result.bytes_written == output.stat().st_size


def test_docx_to_txt_preserves_text_and_table_values(tmp_path):
    source = _docx(tmp_path / "source.docx")
    output = tmp_path / "output.txt"

    _convert(source, output)

    text = output.read_text(encoding="utf-8")
    assert "အဓိကခေါင်းစဉ်" in text
    assert "English and မြန်မာစာ" in text
    assert "Name\tAmount" in text
    assert "Aung\t120" in text


def test_pptx_extracts_slides_in_presentation_order(tmp_path):
    source = _pptx(tmp_path / "slides.pptx")
    output = tmp_path / "slides.md"

    _convert(source, output)

    text = output.read_text(encoding="utf-8")
    assert text.index("Slide one") < text.index("Slide two")
    assert "## Slide 1" in text
    assert "မြန်မာစာ" in text
    assert "animations" in text


def test_xlsx_single_sheet_exports_csv_and_preserves_negative_numbers(tmp_path):
    source = _xlsx(tmp_path / "workbook.xlsx")
    output = tmp_path / "data.csv"

    _convert(source, output)

    assert output.read_bytes() == b"Name,Amount\r\nAung Myint Mo,-25\r\n"


def test_xlsx_multiple_sheets_requires_selection_or_exports_all_to_zip(tmp_path):
    source = _xlsx(tmp_path / "workbook.xlsx", two_sheets=True)
    csv_output = tmp_path / "data.csv"

    with pytest.raises(ConversionError, match="multiple sheets"):
        _convert(source, csv_output)

    selected = tmp_path / "selected.csv"
    _convert(source, selected, sheet_name="Other")
    assert "Second sheet" in selected.read_text(encoding="utf-8")

    all_sheets = tmp_path / "all-sheets.zip"
    _convert(source, all_sheets)
    with zipfile.ZipFile(all_sheets) as archive:
        assert "Data.csv" in archive.namelist()
        assert "Other.csv" in archive.namelist()
        assert "manifest.json" in archive.namelist()
        assert archive.testzip() is None


def test_xlsx_csv_export_neutralizes_formula_like_text(tmp_path):
    source = _xlsx(tmp_path / "formula.xlsx")
    # Replace the first shared string with a formula-like text value.
    with zipfile.ZipFile(source, "r") as original:
        parts = {name: original.read(name) for name in original.namelist()}
    parts["xl/sharedStrings.xml"] = (
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<si><t>=HYPERLINK("https://invalid.example","click")</t></si>'
        '<si><t>Amount</t></si></sst>'
    ).encode()
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, value in parts.items():
            archive.writestr(name, value)
    output = tmp_path / "formula.csv"

    _convert(source, output)

    import csv

    with output.open("r", encoding="utf-8", newline="") as stream:
        rows = list(csv.reader(stream))
    assert rows[0][0].startswith("'=")
    assert rows[0][1] == "Amount"
    assert rows[1][1] == "-25"


def test_office_engine_rejects_existing_output(tmp_path):
    source = _docx(tmp_path / "source.docx")
    output = tmp_path / "out.md"
    output.write_text("preserve", encoding="utf-8")

    with pytest.raises(OutputExistsError):
        _convert(source, output)

    assert output.read_text(encoding="utf-8") == "preserve"


@pytest.mark.parametrize("unsafe_name", ["../escape.txt", "/absolute.txt", "word\\..\\escape.txt"])
def test_office_package_rejects_zip_path_traversal(tmp_path, unsafe_name):
    source = _docx(
        tmp_path / "unsafe.docx",
        extra_entries={unsafe_name: b"not safe"},
    )
    with pytest.raises(ConversionError, match="unsafe|traversal"):
        _convert(source, tmp_path / "out.md")


def test_office_package_rejects_dtd_and_entities(tmp_path):
    source = _docx(
        tmp_path / "dtd.docx",
        document_xml='''<!DOCTYPE w:document [<!ENTITY x "entity-expanded">]>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body><w:p><w:r><w:t>&x;</w:t></w:r></w:p></w:body></w:document>''',
    )
    with pytest.raises(ConversionError, match="DTD or entity"):
        _convert(source, tmp_path / "out.txt")


def test_office_package_rejects_utf16_encoded_dtd_and_entities(tmp_path):
    source = _docx(
        tmp_path / "utf16-dtd.docx",
        document_xml="""<?xml version="1.0" encoding="UTF-16"?>
<!DOCTYPE w:document [<!ENTITY x "entity-expanded">]>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body><w:p><w:r><w:t>&x;</w:t></w:r></w:p></w:body></w:document>""",
    )
    with zipfile.ZipFile(source, "r") as original:
        parts = {name: original.read(name) for name in original.namelist()}
    parts["word/document.xml"] = parts["word/document.xml"].decode("utf-8").encode("utf-16")
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, value in parts.items():
            archive.writestr(name, value)
    with pytest.raises(ConversionError, match="DTD or entity"):
        _convert(source, tmp_path / "out.txt")


def test_office_package_rejects_macros_and_embedded_objects(tmp_path):
    source = _docx(
        tmp_path / "macro.docx",
        extra_entries={"word/vbaProject.bin": b"not executed"},
    )
    with pytest.raises(ConversionError, match="Macros"):
        _convert(source, tmp_path / "out.txt")


def test_office_package_rejects_high_compression_ratio(tmp_path):
    source = _docx(tmp_path / "bomb.docx")
    with zipfile.ZipFile(source, "a", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/oversized.txt", b"A" * (512 * 1024))
    with pytest.raises(ConversionError, match="compression-ratio"):
        _convert(source, tmp_path / "out.txt")


def test_office_package_rejects_invalid_main_content_type(tmp_path):
    source = _make_package(
        tmp_path / "wrong.docx",
        main="word/document.xml",
        content_type="application/xml",
        main_xml="<root/>",
    )
    with pytest.raises(ConversionError, match="content type"):
        _convert(source, tmp_path / "out.txt")


def test_office_engine_rejects_unknown_options_and_unsupported_pairs(tmp_path):
    source = _docx(tmp_path / "source.docx")
    with pytest.raises(ConversionError, match="optional settings"):
        _convert(source, tmp_path / "out.txt", password="x")
    with pytest.raises(ConversionError, match="not supported"):
        _convert(source, tmp_path / "out.pdf")


def test_office_package_validation_checks_cancellation_during_crc_scan(tmp_path):
    source = _docx(tmp_path / "source.docx")
    calls = {"count": 0}

    def cancel_during_validation():
        calls["count"] += 1
        if calls["count"] >= 2:
            raise JobCancelledError("cancelled during Office package validation")

    with pytest.raises(JobCancelledError, match="cancelled during Office package validation"):
        OfficeConversionEngine().convert(
            ConversionRequest(
                source,
                tmp_path / "cancelled.txt",
                cancellation_check=cancel_during_validation,
            )
        )
    assert calls["count"] >= 2
    assert not (tmp_path / "cancelled.txt").exists()


def test_xlsx_rejects_negative_shared_string_index(tmp_path):
    source = _xlsx(tmp_path / "negative-index.xlsx")
    with zipfile.ZipFile(source, "r") as original:
        parts = {name: original.read(name) for name in original.namelist()}
    parts["xl/worksheets/sheet1.xml"] = parts[
        "xl/worksheets/sheet1.xml"
    ].replace(b"<v>0</v>", b"<v>-1</v>", 1)
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, value in parts.items():
            archive.writestr(name, value)
    with pytest.raises(ConversionError, match="shared-string index"):
        _convert(source, tmp_path / "out.csv")


def test_xlsx_rejects_cell_reference_that_disagrees_with_parent_row(tmp_path):
    source = _xlsx(tmp_path / "mismatched-row.xlsx")
    with zipfile.ZipFile(source, "r") as original:
        parts = {name: original.read(name) for name in original.namelist()}
    parts["xl/worksheets/sheet1.xml"] = parts[
        "xl/worksheets/sheet1.xml"
    ].replace(b'r="A1"', b'r="A2"', 1)
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, value in parts.items():
            archive.writestr(name, value)
    with pytest.raises(ConversionError, match="does not match its parent row"):
        _convert(source, tmp_path / "out.csv")


def test_xlsx_rejects_case_insensitive_duplicate_sheet_names(tmp_path):
    source = _xlsx(tmp_path / "duplicate-sheets.xlsx", two_sheets=True)
    with zipfile.ZipFile(source, "r") as original:
        parts = {name: original.read(name) for name in original.namelist()}
    parts["xl/workbook.xml"] = parts["xl/workbook.xml"].replace(
        b'name="Other"', b'name="data"', 1
    )
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, value in parts.items():
            archive.writestr(name, value)
    with pytest.raises(ConversionError, match="unique"):
        _convert(source, tmp_path / "out.zip")


def test_office_engine_checks_cancellation_before_work(tmp_path):
    source = _docx(tmp_path / "source.docx")
    calls = {"count": 0}

    def cancel():
        calls["count"] += 1
        raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError, match="cancelled"):
        OfficeConversionEngine().convert(
            ConversionRequest(source, tmp_path / "out.txt", cancellation_check=cancel)
        )
    assert calls["count"] == 1
    assert not (tmp_path / "out.txt").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlink fixture semantics")
def test_office_engine_rejects_symlink_input(tmp_path):
    original = _docx(tmp_path / "original.docx")
    link = tmp_path / "link.docx"
    try:
        link.symlink_to(original)
    except OSError:
        pytest.skip("Symlink creation is not permitted")
    with pytest.raises(ConversionError, match="non-link"):
        _convert(link, tmp_path / "out.txt")
    assert original.is_file()



def test_office_package_rejects_entry_count_over_limit(tmp_path, monkeypatch):
    source = _docx(
        tmp_path / "too-many-entries.docx",
        extra_entries={"word/extra.bin": b"x"},
    )
    monkeypatch.setattr(office_conversion, "MAX_ZIP_ENTRIES", 3)

    with pytest.raises(ConversionError, match="invalid number of ZIP entries"):
        _convert(source, tmp_path / "out.txt")

    assert not (tmp_path / "out.txt").exists()


def test_office_package_rejects_oversized_member(tmp_path, monkeypatch):
    source = _docx(
        tmp_path / "oversized-member.docx",
        extra_entries={"word/extra.bin": b"x" * 32},
    )
    monkeypatch.setattr(office_conversion, "MAX_MEMBER_BYTES", 16)

    with pytest.raises(ConversionError, match="oversized entry"):
        _convert(source, tmp_path / "out.txt")


def test_office_package_rejects_combined_uncompressed_size_over_limit(
    tmp_path, monkeypatch
):
    source = _docx(tmp_path / "expanded-package.docx")
    monkeypatch.setattr(office_conversion, "MAX_TOTAL_UNCOMPRESSED_BYTES", 32)

    with pytest.raises(ConversionError, match="expands beyond the safe size limit"):
        _convert(source, tmp_path / "out.txt")


def test_office_xml_part_limit_is_enforced_before_xml_parse(tmp_path, monkeypatch):
    source = _docx(tmp_path / "oversized-xml.docx")
    monkeypatch.setattr(office_conversion, "MAX_XML_BYTES", 8)

    with pytest.raises(ConversionError, match="part exceeds its size limit"):
        _convert(source, tmp_path / "out.txt")


def test_office_conversion_output_limit_is_enforced(tmp_path, monkeypatch):
    source = _docx(tmp_path / "output-limit.docx")
    monkeypatch.setattr(office_conversion, "MAX_OUTPUT_BYTES", 8)

    with pytest.raises(ConversionError, match="output exceeds"):
        _convert(source, tmp_path / "out.txt")

    assert not (tmp_path / "out.txt").exists()


def test_office_rejects_corrupt_zip_container(tmp_path):
    source = tmp_path / "corrupt.docx"
    source.write_bytes(bytes((0x50, 0x4B, 0x03, 0x04)) + b"truncated-container")

    with pytest.raises(ConversionError, match="valid, safe OOXML package"):
        _convert(source, tmp_path / "out.txt")


def test_office_rejects_malformed_xml_part(tmp_path):
    source = _docx(
        tmp_path / "malformed-xml.docx",
        document_xml="<w:document><w:body><w:p></w:body></w:document>",
    )

    with pytest.raises(ConversionError, match="malformed or uses an unsupported encoding"):
        _convert(source, tmp_path / "out.txt")
