"""Bounded, offline text extraction from OOXML Office containers.

This engine performs structural text extraction only. It does not render Office
layouts, execute macros, resolve external links, evaluate formulas, or preserve
images/animations. It uses Python's standard library and requires no Office
installation or network access.
"""
from __future__ import annotations

import codecs
import csv
import json
import os
import posixpath
import re
import stat
import zipfile
from contextlib import contextmanager
from io import BytesIO, StringIO
from pathlib import Path
from typing import Callable, Iterator
from xml.etree import ElementTree as ET

from app.core.errors import ConversionError, OutputExistsError
from app.jobs.errors import JobCancelledError
from app.engines.base import (
    BaseConversionEngine,
    ConversionRequest,
    ConversionResult,
)

MAX_INPUT_BYTES = 128 * 1024 * 1024
MAX_ZIP_ENTRIES = 10_000
MAX_MEMBER_BYTES = 64 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED_BYTES = 512 * 1024 * 1024
MAX_COMPRESSION_RATIO = 250
MAX_XML_BYTES = 16 * 1024 * 1024
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
MAX_WORKSHEET_ROWS = 250_000
MAX_WORKSHEET_COLUMNS = 4_096
MAX_WORKSHEET_CELLS = 250_000
MAX_WORKBOOK_CELLS = 500_000

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT = "http://schemas.openxmlformats.org/package/2006/content-types"

_XML_DOCTYPE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_CELL_REFERENCE = re.compile(r"^([A-Z]{1,3})([1-9][0-9]*)$")
_NUMERIC_CELL = re.compile(r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?$")
_UNSAFE_SHEET_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _decode_xml_for_security(raw: bytes) -> str:
    """Decode XML before scanning declarations, including UTF-16/32 byte forms."""
    if raw.startswith(codecs.BOM_UTF32_LE) or raw.startswith(codecs.BOM_UTF32_BE):
        encoding = "utf-32"
    elif raw.startswith(codecs.BOM_UTF16_LE) or raw.startswith(codecs.BOM_UTF16_BE):
        encoding = "utf-16"
    elif raw.startswith(codecs.BOM_UTF8):
        encoding = "utf-8-sig"
    elif raw.startswith(b"\x00\x00\x00<"):
        encoding = "utf-32-be"
    elif raw.startswith(b"<\x00\x00\x00"):
        encoding = "utf-32-le"
    elif raw.startswith(b"\x00<\x00"):
        encoding = "utf-16-be"
    elif raw.startswith(b"<\x00?"):
        encoding = "utf-16-le"
    elif raw.startswith(b"<\x00"):
        encoding = "utf-16-le"
    elif raw.startswith(b"\x00<"):
        encoding = "utf-16-be"
    else:
        encoding = "utf-8-sig"
    try:
        return raw.decode(encoding)
    except UnicodeDecodeError as exc:
        raise ConversionError("Office XML uses an unsupported or malformed encoding") from exc


def _q(namespace: str, local: str) -> str:
    return "{" + namespace + "}" + local


def _check_cancel(request: ConversionRequest) -> None:
    if request.cancellation_check is not None:
        request.cancellation_check()


def _column_number(letters: str) -> int:
    value = 0
    for char in letters:
        value = value * 26 + ord(char) - ord("A") + 1
    return value


def _safe_markdown_cell(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("|", "\\|")
        .replace("\r\n", "<br>")
        .replace("\n", "<br>")
        .replace("\r", "<br>")
    )


def _safe_csv_text(value: str) -> str:
    # Preserve numeric negatives while neutralizing spreadsheet formula text.
    candidate = value.lstrip(" \t\r\n")
    if candidate.startswith(("=", "+", "-", "@")) and not _NUMERIC_CELL.fullmatch(candidate):
        return "'" + value
    return value

def _safe_sheet_filename(name: str, index: int, used: set[str]) -> str:
    cleaned = _UNSAFE_SHEET_CHARS.sub("_", name).strip(" .")
    if not cleaned:
        cleaned = f"sheet-{index:03d}"
    cleaned = cleaned[:80]
    candidate = cleaned
    suffix = 1
    while candidate.casefold() in used:
        candidate = f"{cleaned[:72]}-{suffix}"
        suffix += 1
    used.add(candidate.casefold())
    return candidate + ".csv"


class _OOXMLPackage:
    """Validated, bounded ZIP package with safe internal relationship lookup."""

    def __init__(
        self,
        archive: zipfile.ZipFile,
        cancellation_check: Callable[[], None] | None = None,
    ) -> None:
        self.archive = archive
        self._cancellation_check = cancellation_check
        self.infos: dict[str, zipfile.ZipInfo] = {}
        self._validate_container()

    def _check_cancelled(self) -> None:
        if self._cancellation_check is not None:
            self._cancellation_check()

    def _validate_container(self) -> None:
        infos = self.archive.infolist()
        if not infos or len(infos) > MAX_ZIP_ENTRIES:
            raise ConversionError("Office package has an invalid number of ZIP entries")

        total_size = 0
        seen: set[str] = set()
        for index, info in enumerate(infos):
            if index % 32 == 0:
                self._check_cancelled()
            name = info.filename
            if not isinstance(name, str) or not name or "\x00" in name:
                raise ConversionError("Office package contains an invalid ZIP entry name")
            if "\\" in name or name.startswith("/") or name.startswith("//"):
                raise ConversionError("Office package contains an unsafe ZIP path")
            parts = name.split("/")
            if info.is_dir() and parts[-1] == "":
                parts = parts[:-1]
            if (
                not parts
                or any(part in {"", ".", ".."} for part in parts)
                or ":" in parts[0]
            ):
                raise ConversionError("Office package contains a path traversal entry")

            normalized = name.casefold()
            if normalized in seen:
                raise ConversionError("Office package contains duplicate ZIP paths")
            seen.add(normalized)

            if info.flag_bits & 0x1:
                raise ConversionError("Encrypted Office ZIP entries are not supported")
            if info.compress_type not in {
                zipfile.ZIP_STORED,
                zipfile.ZIP_DEFLATED,
            }:
                raise ConversionError("Office package uses an unsupported ZIP compression method")
            if info.file_size < 0 or info.file_size > MAX_MEMBER_BYTES:
                raise ConversionError("Office package contains an oversized entry")
            total_size += info.file_size
            if total_size > MAX_TOTAL_UNCOMPRESSED_BYTES:
                raise ConversionError("Office package expands beyond the safe size limit")
            if info.file_size:
                if info.compress_size <= 0:
                    raise ConversionError("Office package contains an invalid compressed entry")
                ratio = info.file_size / info.compress_size
                if ratio > MAX_COMPRESSION_RATIO:
                    raise ConversionError("Office package exceeds the compression-ratio limit")

            unix_mode = (info.external_attr >> 16) & 0xFFFF
            file_type = stat.S_IFMT(unix_mode)
            if file_type not in {0, stat.S_IFREG, stat.S_IFDIR}:
                raise ConversionError("Office package contains a link or special-file entry")
            self.infos[name] = info

        # Reject active content and embedded executable components. This
        # extractor does not need macros, ActiveX controls or OLE embeddings.
        for name in seen:
            if (
                "vbaproject.bin" in name
                or "activex/" in name
                or "embeddings/" in name
                or "externallinks/" in name
            ):
                raise ConversionError("Macros, ActiveX and embedded OLE objects are not supported")

        # Validate CRCs in bounded chunks. ZipFile.testzip() has no
        # cancellation hook; streaming each member keeps cancellation
        # responsive even for a package close to the expansion-size limit.
        try:
            for index, info in enumerate(infos):
                if info.is_dir():
                    continue
                self._check_cancelled()
                consumed = 0
                with self.archive.open(info, "r") as member:
                    while True:
                        chunk = member.read(1024 * 1024)
                        if not chunk:
                            break
                        consumed += len(chunk)
                        if consumed > info.file_size:
                            raise ConversionError(
                                "Office ZIP entry expands beyond its declared size"
                            )
                        self._check_cancelled()
                if consumed != info.file_size:
                    raise ConversionError(
                        "Office ZIP entry size does not match its directory record"
                    )
        except ConversionError:
            raise
        except (OSError, RuntimeError, EOFError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
            raise ConversionError("Office ZIP package is corrupt") from exc

    def read_bytes(self, name: str, *, limit: int = MAX_MEMBER_BYTES) -> bytes:
        info = self.infos.get(name)
        if info is None or info.is_dir():
            raise ConversionError(f"Office package is missing required part: {name}")
        if info.file_size > limit:
            raise ConversionError(f"Office package part exceeds its size limit: {name}")
        try:
            with self.archive.open(info, "r") as stream:
                data = stream.read(limit + 1)
        except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
            raise ConversionError(f"Could not safely read Office package part: {name}") from exc
        if len(data) > limit or len(data) != info.file_size:
            raise ConversionError(f"Office package part changed or exceeded its size limit: {name}")
        return data

    def read_xml(self, name: str) -> ET.Element:
        raw = self.read_bytes(name, limit=MAX_XML_BYTES)
        decoded = _decode_xml_for_security(raw)
        if _XML_DOCTYPE.search(decoded):
            raise ConversionError("Office XML containing DTD or entity declarations is not supported")
        try:
            return ET.fromstring(raw)
        except (ET.ParseError, LookupError, UnicodeError, ValueError) as exc:
            raise ConversionError(f"Office XML part is malformed or uses an unsupported encoding: {name}") from exc

    @staticmethod
    def relationship_part(source_part: str) -> str:
        parent = posixpath.dirname(source_part)
        basename = posixpath.basename(source_part)
        return posixpath.join(parent, "_rels", basename + ".rels") if parent else "_rels/" + basename + ".rels"

    @staticmethod
    def resolve_target(source_part: str, target: str) -> str:
        if (
            not target
            or "\\" in target
            or "\x00" in target
            or ":" in target
            or target.startswith("//")
        ):
            raise ConversionError("Office relationship contains an unsafe target")
        candidate = target.lstrip("/") if target.startswith("/") else posixpath.join(
            posixpath.dirname(source_part), target
        )
        resolved = posixpath.normpath(candidate)
        if (
            resolved in {"", ".", ".."}
            or resolved.startswith("../")
            or resolved.startswith("/")
        ):
            raise ConversionError("Office relationship escapes the package root")
        return resolved

    def relationships(self, source_part: str) -> dict[str, tuple[str, str]]:
        relation_path = self.relationship_part(source_part)
        root = self.read_xml(relation_path)
        result: dict[str, tuple[str, str]] = {}
        for item in root.findall(_q(_REL, "Relationship")):
            relation_id = item.attrib.get("Id", "")
            relation_type = item.attrib.get("Type", "")
            target = item.attrib.get("Target", "")
            target_mode = item.attrib.get("TargetMode", "Internal")
            if not relation_id or relation_id in result:
                raise ConversionError("Office package contains invalid relationship identifiers")
            if target_mode.casefold() == "external":
                # Never follow external links or resolve remote resources.
                if relation_type.endswith("/officeDocument"):
                    raise ConversionError("External Office main-document relationships are not supported")
                continue
            if target_mode != "Internal":
                raise ConversionError("Office package contains an unknown relationship mode")
            result[relation_id] = (
                self.resolve_target(source_part, target),
                relation_type,
            )
        return result

    def main_part(self, expected_type: str) -> str:
        root_rels = self.relationships("")
        mains = [
            target
            for target, relation_type in root_rels.values()
            if relation_type.endswith("/officeDocument")
        ]
        if len(mains) != 1:
            raise ConversionError("Office package must have exactly one internal main-document part")
        main = mains[0]
        content_types = self.read_xml("[Content_Types].xml")
        matches = [
            item.attrib.get("ContentType", "")
            for item in content_types.findall(_q(_CT, "Override"))
            if item.attrib.get("PartName", "").lstrip("/") == main
        ]
        if len(matches) != 1 or expected_type not in matches[0]:
            raise ConversionError("Office main-document content type does not match its extension")
        return main


@contextmanager
def _open_ooxml(
    path: Path,
    cancellation_check: Callable[[], None] | None = None,
) -> Iterator[_OOXMLPackage]:
    """Open one regular, non-reparse Office file without following a symlink."""
    try:
        before = path.lstat()
    except OSError as exc:
        raise ConversionError("Cannot inspect the Office input file") from exc
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    if (
        not stat.S_ISREG(before.st_mode)
        or getattr(before, "st_file_attributes", 0) & reparse_flag
    ):
        raise ConversionError("Office input must be a regular, non-link file")
    if before.st_size <= 0 or before.st_size > MAX_INPUT_BYTES:
        raise ConversionError("Office input is empty or exceeds the 128 MiB limit")

    flags = (
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    descriptor: int | None = None
    try:
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = None
            opened = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(opened.st_mode)
                or not opened.st_ino
                or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino)
                or opened.st_size != before.st_size
            ):
                raise ConversionError("Office input changed while being opened")
            with zipfile.ZipFile(stream, "r") as archive:
                package = _OOXMLPackage(archive, cancellation_check)
                yield package
            after = os.fstat(stream.fileno())
            if (
                (after.st_dev, after.st_ino) != (opened.st_dev, opened.st_ino)
                or after.st_size != opened.st_size
                or getattr(after, "st_mtime_ns", None) != getattr(opened, "st_mtime_ns", None)
            ):
                raise ConversionError("Office input changed while being processed")
    except (ConversionError, JobCancelledError):
        raise
    except (OSError, RuntimeError, EOFError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
        raise ConversionError("Office input is not a valid, safe OOXML package") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)


class OfficeConversionEngine(BaseConversionEngine):
    """Extract bounded document text and worksheet data from DOCX/XLSX/PPTX."""

    @property
    def engine_id(self) -> str:
        return "python-ooxml-extract"

    @property
    def name(self) -> str:
        return "Microsoft Office Open XML structural text extraction"

    @property
    def supported_input_formats(self) -> frozenset[str]:
        return frozenset({"docx", "xlsx", "pptx"})

    @property
    def supported_output_formats(self) -> frozenset[str]:
        return frozenset({"txt", "md", "csv", "zip"})

    def can_convert(self, input_format: str, output_format: str) -> bool:
        try:
            source = input_format.strip().lower().lstrip(".")
            target = output_format.strip().lower().lstrip(".")
        except AttributeError:
            return False
        if source in {"docx", "pptx"}:
            return target in {"txt", "md"}
        if source == "xlsx":
            return target in {"txt", "md", "csv", "zip"}
        return False

    @staticmethod
    def _paragraph_text(paragraph: ET.Element) -> str:
        chunks: list[str] = []
        for item in paragraph.iter():
            if item.tag == _q(_W, "t") or item.tag == _q(_A, "t"):
                chunks.append(item.text or "")
            elif item.tag == _q(_W, "tab") or item.tag == _q(_A, "tab"):
                chunks.append("\t")
            elif item.tag in {_q(_W, "br"), _q(_W, "cr"), _q(_A, "br")}:
                chunks.append("\n")
        return "".join(chunks)

    @staticmethod
    def _word_heading_level(paragraph: ET.Element) -> int | None:
        style = paragraph.find(f"{_q(_W, 'pPr')}/{_q(_W, 'pStyle')}")
        if style is None:
            return None
        name = style.attrib.get(_q(_W, "val"), "")
        match = re.fullmatch(r"Heading([1-6])", name, flags=re.IGNORECASE)
        return int(match.group(1)) if match else None

    @staticmethod
    def _render_table(rows: list[list[str]], target: str) -> str:
        if not rows:
            return ""
        width = max((len(row) for row in rows), default=0)
        normalized = [row + [""] * (width - len(row)) for row in rows]
        if not width:
            return ""
        if target == "md":
            header = normalized[0]
            output = [
                "| " + " | ".join(_safe_markdown_cell(value) for value in header) + " |",
                "| " + " | ".join("---" for _ in range(width)) + " |",
            ]
            output.extend(
                "| " + " | ".join(_safe_markdown_cell(value) for value in row) + " |"
                for row in normalized[1:]
            )
            return "\n".join(output)
        return "\n".join("\t".join(row) for row in normalized)

    def _docx_text(self, package: _OOXMLPackage, request: ConversionRequest, target: str) -> str:
        main = package.main_part("wordprocessingml.document.main+xml")
        root = package.read_xml(main)
        body = root.find(f".//{_q(_W, 'body')}")
        if body is None:
            raise ConversionError("DOCX document body is missing")
        blocks: list[str] = []
        for index, child in enumerate(list(body), start=1):
            if index % 100 == 0:
                _check_cancel(request)
            if child.tag == _q(_W, "p"):
                value = self._paragraph_text(child)
                if not value:
                    continue
                level = self._word_heading_level(child)
                if target == "md" and level is not None:
                    blocks.append("#" * level + " " + value)
                else:
                    blocks.append(value)
            elif child.tag == _q(_W, "tbl"):
                rows: list[list[str]] = []
                for row in child.findall(_q(_W, "tr")):
                    cells = []
                    for cell in row.findall(_q(_W, "tc")):
                        paragraphs = [
                            self._paragraph_text(p)
                            for p in cell.findall(_q(_W, "p"))
                        ]
                        cells.append("<br>".join(value for value in paragraphs if value))
                    rows.append(cells)
                table = self._render_table(rows, target)
                if table:
                    blocks.append(table)
        text = "\n\n".join(blocks).strip()
        if target == "md" and text:
            text = (
                "> Text-only DOCX extraction. Page layout, images, footnotes, "
                "comments, fields and embedded objects are not preserved.\n\n"
                + text
            )
        return text + ("\n" if text else "")

    def _pptx_text(self, package: _OOXMLPackage, request: ConversionRequest, target: str) -> str:
        main = package.main_part("presentationml.presentation.main+xml")
        presentation = package.read_xml(main)
        slide_list = presentation.find(f".//{_q(_P, 'sldIdLst')}")
        if slide_list is None:
            raise ConversionError("PPTX presentation does not contain a slide list")
        relationships = package.relationships(main)
        blocks: list[str] = []
        slide_ids = list(slide_list.findall(_q(_P, "sldId")))
        if not slide_ids:
            raise ConversionError("PPTX presentation contains no slides")
        if len(slide_ids) > 10_000:
            raise ConversionError("PPTX contains too many slides")
        for number, slide_id in enumerate(slide_ids, start=1):
            if number % 25 == 0:
                _check_cancel(request)
            relationship_id = slide_id.attrib.get(_q(_R, "id"), "")
            relation = relationships.get(relationship_id)
            if relation is None or not relation[1].endswith("/slide"):
                raise ConversionError("PPTX slide relationship is missing or invalid")
            slide = package.read_xml(relation[0])
            paragraphs: list[str] = []
            for paragraph in slide.findall(f".//{_q(_A, 'p')}"):
                value = self._paragraph_text(paragraph).strip()
                if value:
                    paragraphs.append(value)
            if paragraphs:
                heading = f"## Slide {number}" if target == "md" else f"Slide {number}"
                blocks.append(heading + "\n" + "\n".join(paragraphs))
        text = "\n\n".join(blocks).strip()
        if target == "md" and text:
            text = (
                "> Text-only PPTX extraction. Slide layout, images, charts, "
                "animations, speaker notes and embedded objects are not preserved.\n\n"
                + text
            )
        return text + ("\n" if text else "")

    @staticmethod
    def _shared_strings(package: _OOXMLPackage, relationships: dict[str, tuple[str, str]]) -> list[str]:
        shared_parts = [
            target
            for target, relation_type in relationships.values()
            if relation_type.endswith("/sharedStrings")
        ]
        if not shared_parts:
            return []
        if len(shared_parts) != 1:
            raise ConversionError("XLSX must contain at most one shared-string table")
        root = package.read_xml(shared_parts[0])
        items = root.findall(_q(_S, "si"))
        if len(items) > 500_000:
            raise ConversionError("XLSX shared-string table exceeds the safe item limit")
        output = []
        for item in items:
            output.append("".join(node.text or "" for node in item.iter(_q(_S, "t"))))
        return output

    @staticmethod
    def _cell_value(cell: ET.Element, shared_strings: list[str]) -> str:
        kind = cell.attrib.get("t", "n")
        if kind == "inlineStr":
            inline = cell.find(_q(_S, "is"))
            return (
                "".join(node.text or "" for node in inline.iter(_q(_S, "t")))
                if inline is not None else ""
            )
        value_node = cell.find(_q(_S, "v"))
        if value_node is None:
            return ""
        value = value_node.text or ""
        if kind == "s":
            try:
                index = int(value)
            except ValueError as exc:
                raise ConversionError("XLSX contains an invalid shared-string index") from exc
            if index < 0 or index >= len(shared_strings):
                raise ConversionError("XLSX contains an invalid shared-string index")
            return shared_strings[index]
        if kind == "b":
            if value not in {"0", "1"}:
                raise ConversionError("XLSX contains an invalid boolean cell")
            return "TRUE" if value == "1" else "FALSE"
        if kind == "e":
            return value
        if kind in {"n", "str", "d"}:
            return value
        raise ConversionError(f"XLSX contains an unsupported cell type: {kind}")

    def _xlsx_sheets(self, package: _OOXMLPackage, request: ConversionRequest):
        main = package.main_part("spreadsheetml.sheet.main+xml")
        workbook = package.read_xml(main)
        relationships = package.relationships(main)
        strings = self._shared_strings(package, relationships)
        sheet_list = workbook.find(f".//{_q(_S, 'sheets')}")
        if sheet_list is None:
            raise ConversionError("XLSX workbook does not contain a sheet list")
        sheet_nodes = list(sheet_list.findall(_q(_S, "sheet")))
        if not sheet_nodes or len(sheet_nodes) > 1_000:
            raise ConversionError("XLSX workbook has an invalid number of worksheets")
        sheets: list[tuple[str, list[list[str]]]] = []
        seen_sheet_names: set[str] = set()
        total_expanded_cells = 0
        for sheet_index, sheet_node in enumerate(sheet_nodes, start=1):
            _check_cancel(request)
            name = sheet_node.attrib.get("name", "")
            normalized_name = name.casefold()
            if not name or normalized_name in seen_sheet_names:
                raise ConversionError("XLSX worksheet names must be non-empty and unique")
            seen_sheet_names.add(normalized_name)
            relationship_id = sheet_node.attrib.get(_q(_R, "id"), "")
            relation = relationships.get(relationship_id)
            if relation is None or not relation[1].endswith("/worksheet"):
                raise ConversionError("XLSX worksheet relationship is missing or invalid")
            root = package.read_xml(relation[0])
            data_node = root.find(_q(_S, "sheetData"))
            rows: list[list[str]] = []
            if data_node is not None:
                row_map: dict[int, dict[int, str]] = {}
                max_row = 0
                max_column = 0
                cell_count = 0
                for row_index, row_node in enumerate(data_node.findall(_q(_S, "row"))):
                    if row_index % 128 == 0:
                        _check_cancel(request)
                    try:
                        row_number = int(row_node.attrib.get("r", "0"))
                    except ValueError as exc:
                        raise ConversionError("XLSX contains an invalid worksheet row number") from exc
                    if row_number < 1 or row_number > MAX_WORKSHEET_ROWS:
                        raise ConversionError("XLSX worksheet row exceeds the processing limit")
                    cells: dict[int, str] = {}
                    for cell_index, cell_node in enumerate(row_node.findall(_q(_S, "c"))):
                        if cell_index % 128 == 0:
                            _check_cancel(request)
                        reference = cell_node.attrib.get("r", "")
                        match = _CELL_REFERENCE.fullmatch(reference)
                        if match is None:
                            raise ConversionError("XLSX contains an invalid cell reference")
                        if int(match.group(2)) != row_number:
                            raise ConversionError("XLSX cell reference does not match its parent row")
                        column_number = _column_number(match.group(1))
                        if column_number > MAX_WORKSHEET_COLUMNS:
                            raise ConversionError("XLSX worksheet column exceeds the processing limit")
                        if column_number in cells:
                            raise ConversionError("XLSX worksheet contains a duplicate cell reference")
                        cells[column_number] = self._cell_value(cell_node, strings)
                        cell_count += 1
                        if cell_count > MAX_WORKSHEET_CELLS:
                            raise ConversionError("XLSX worksheet exceeds the cell-count limit")
                    if row_number in row_map:
                        raise ConversionError("XLSX worksheet contains a duplicate row")
                    row_map[row_number] = cells
                    max_row = max(max_row, row_number)
                    if cells:
                        max_column = max(max_column, max(cells))
                if max_row and max_column:
                    expanded_cells = max_row * max_column
                    total_expanded_cells += expanded_cells
                    if expanded_cells > MAX_WORKSHEET_CELLS:
                        raise ConversionError("XLSX sparse worksheet expands beyond the cell-count limit")
                    if total_expanded_cells > MAX_WORKBOOK_CELLS:
                        raise ConversionError("XLSX workbook expands beyond the total cell-count limit")
                    for row_number in range(1, max_row + 1):
                        if row_number % 128 == 0:
                            _check_cancel(request)
                        current = row_map.get(row_number, {})
                        rows.append([
                            current.get(column, "")
                            for column in range(1, max_column + 1)
                        ])
            sheets.append((name, rows))
        return sheets

    @staticmethod
    def _rows_to_text(rows: list[list[str]], target: str) -> str:
        stream = StringIO(newline="")
        delimiter = "\t" if target == "txt" else ","
        line_terminator = "\r\n" if target == "csv" else "\n"
        writer = csv.writer(stream, delimiter=delimiter, lineterminator=line_terminator)
        for row in rows:
            values = [_safe_csv_text(value) for value in row]
            writer.writerow(values)
        return stream.getvalue()

    @staticmethod
    def _rows_to_markdown(rows: list[list[str]]) -> str:
        if not rows:
            return ""
        width = max((len(row) for row in rows), default=0)
        if not width:
            return ""
        normalized = [row + [""] * (width - len(row)) for row in rows]

        def render(row: list[str]) -> str:
            return "| " + " | ".join(_safe_markdown_cell(value) for value in row) + " |"

        return "\n".join([
            render(normalized[0]),
            "| " + " | ".join("---" for _ in range(width)) + " |",
            *(render(row) for row in normalized[1:]),
        ]) + "\n"

    def _xlsx_output(
        self,
        package: _OOXMLPackage,
        request: ConversionRequest,
        target: str,
    ) -> bytes:
        sheets = self._xlsx_sheets(package, request)
        options = dict(request.options)
        if target == "zip":
            if options:
                raise ConversionError("XLSX all-sheet ZIP export does not accept options")
            buffer = BytesIO()
            used: set[str] = set()
            manifest = {
                "format": "IUC-XLSX-CSV-export",
                "note": "Values are exported as stored; formulas are not recalculated and date serials are not formatted.",
                "sheets": [],
            }
            with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as output:
                for index, (sheet_name, rows) in enumerate(sheets, start=1):
                    _check_cancel(request)
                    filename = _safe_sheet_filename(sheet_name, index, used)
                    csv_data = self._rows_to_text(rows, "csv").encode("utf-8")
                    if len(csv_data) > MAX_OUTPUT_BYTES:
                        raise ConversionError("XLSX worksheet output exceeds the size limit")
                    output.writestr(filename, csv_data)
                    manifest["sheets"].append({
                        "name": sheet_name,
                        "file": filename,
                        "rows": len(rows),
                    })
                output.writestr(
                    "manifest.json",
                    json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
                )
            result = buffer.getvalue()
            if len(result) > MAX_OUTPUT_BYTES:
                raise ConversionError("XLSX ZIP export exceeds the output-size limit")
            return result

        sheet_name = options.pop("sheet_name", None)
        if options:
            raise ConversionError("XLSX export accepts only the sheet_name option")
        if sheet_name is not None and not isinstance(sheet_name, str):
            raise ConversionError("XLSX sheet_name must be text")
        if sheet_name is None:
            if len(sheets) != 1:
                raise ConversionError(
                    "This workbook has multiple sheets; choose sheet_name or export all sheets to ZIP"
                )
            selected = sheets[0]
        else:
            matches = [sheet for sheet in sheets if sheet[0] == sheet_name]
            if len(matches) != 1:
                raise ConversionError(f"XLSX worksheet was not found: {sheet_name}")
            selected = matches[0]
        rows = selected[1]
        if target == "md":
            note = (
                "> Structural XLSX extraction. Formula cells use stored cached values; "
                "formulas are not recalculated and date serials are not formatted.\n\n"
            )
            return (note + self._rows_to_markdown(rows)).encode("utf-8")
        return self._rows_to_text(rows, target).encode("utf-8")

    @staticmethod
    def _write_output(request: ConversionRequest, output: bytes) -> ConversionResult:
        if len(output) > MAX_OUTPUT_BYTES:
            raise ConversionError("Office conversion output exceeds the 64 MiB limit")
        try:
            with request.output_path.open("xb") as stream:
                stream.write(output)
                stream.flush()
                os.fsync(stream.fileno())
        except FileExistsError as exc:
            raise OutputExistsError("Office output already exists") from exc
        except OSError as exc:
            raise ConversionError("Could not write the Office text extraction output") from exc
        try:
            info = request.output_path.lstat()
        except OSError as exc:
            raise ConversionError("Office output disappeared after writing") from exc
        if not stat.S_ISREG(info.st_mode) or info.st_size != len(output):
            raise ConversionError("Office output failed its final validation")
        return ConversionResult(
            input_path=request.input_path,
            output_path=request.output_path,
            engine_id="python-ooxml-extract",
            bytes_written=len(output),
        )

    def convert(self, request: ConversionRequest) -> ConversionResult:
        source = request.input_format
        target = request.output_format
        if not self.can_convert(source, target):
            raise ConversionError(f"The conversion {source.upper()} to {target.upper()} is not supported")
        if request.additional_input_paths:
            raise ConversionError("Office structural extraction accepts exactly one input file")
        _check_cancel(request)
        with _open_ooxml(
            request.input_path,
            cancellation_check=request.cancellation_check,
        ) as package:
            if source == "docx":
                if request.options:
                    raise ConversionError("DOCX text extraction does not accept optional settings")
                text = self._docx_text(package, request, target)
                output = text.encode("utf-8")
            elif source == "pptx":
                if request.options:
                    raise ConversionError("PPTX text extraction does not accept optional settings")
                text = self._pptx_text(package, request, target)
                output = text.encode("utf-8")
            else:
                output = self._xlsx_output(package, request, target)
        _check_cancel(request)
        return self._write_output(request, output)
