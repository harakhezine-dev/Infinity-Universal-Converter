"""Bounded, offline TXT/CSV/Markdown conversion using Python's standard library.

Supported operations:
- TXT to Markdown: preserve text inside a fenced code block.
- TXT to CSV: one CSV record per source line, with one text column.
- Markdown to TXT: remove common Markdown presentation syntax.
- CSV to TXT: emit tab-separated text.
- CSV to Markdown: render a Markdown table.
No network access or external conversion engine is used.
"""
from __future__ import annotations

import csv
import os
import re
import stat
from io import StringIO
from pathlib import Path
from typing import Iterable

from app.core.errors import ConversionError, OutputExistsError
from app.engines.base import (
    BaseConversionEngine,
    ConversionRequest,
    ConversionResult,
)

MAX_TEXT_BYTES = 32 * 1024 * 1024
MAX_CSV_ROWS = 200_000
MAX_CSV_COLUMNS = 4096
MAX_CSV_FIELD_CHARS = 1024 * 1024
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
csv.field_size_limit(MAX_CSV_FIELD_CHARS)

_TICK = chr(96)
_MARKDOWN_LINK = re.compile(r"""!?\[([^\]]*)\]\(([^)\s]+)(?:\s+['"][^)]*['"])?\)""")
_MARKDOWN_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+")
_MARKDOWN_LIST = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)")
_MARKDOWN_HTML = re.compile(r"</?[A-Za-z][^>]*>")


class TextConversionEngine(BaseConversionEngine):
    """Convert supported text interchange formats without external tools."""

    @property
    def engine_id(self) -> str:
        return "python-text"

    @property
    def name(self) -> str:
        return "Text, CSV and Markdown (Python standard library)"

    @property
    def supported_input_formats(self) -> frozenset[str]:
        return frozenset({"txt", "md", "csv"})

    @property
    def supported_output_formats(self) -> frozenset[str]:
        return frozenset({"txt", "md", "csv"})

    @staticmethod
    def _check_cancel(request: ConversionRequest) -> None:
        if request.cancellation_check is not None:
            request.cancellation_check()

    @staticmethod
    def _read_utf8(path: Path) -> str:
        try:
            info = path.lstat()
        except OSError as exc:
            raise ConversionError("Cannot inspect the text input file") from exc
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        if (
            not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & reparse_flag
        ):
            raise ConversionError("Text input must be a regular non-link file")
        if info.st_size > MAX_TEXT_BYTES:
            raise ConversionError(
                f"Text input exceeds the {MAX_TEXT_BYTES // (1024 * 1024)} MiB limit"
            )

        flags = (
            os.O_RDONLY
            | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
        )
        try:
            descriptor = os.open(path, flags)
            with os.fdopen(descriptor, "rb") as stream:
                opened = os.fstat(stream.fileno())
                if (
                    not stat.S_ISREG(opened.st_mode)
                    or not opened.st_ino
                    or (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino)
                    or opened.st_size > MAX_TEXT_BYTES
                ):
                    raise ConversionError("Text input changed while being opened")
                raw = stream.read(MAX_TEXT_BYTES + 1)
                after = os.fstat(stream.fileno())
                if (
                    len(raw) > MAX_TEXT_BYTES
                    or len(raw) != opened.st_size
                    or after.st_size != opened.st_size
                    or getattr(after, "st_mtime_ns", None)
                    != getattr(opened, "st_mtime_ns", None)
                ):
                    raise ConversionError("Text input changed while being read")
        except ConversionError:
            raise
        except OSError as exc:
            raise ConversionError("Cannot safely read the text input file") from exc

        try:
            return raw.decode("utf-8-sig", errors="strict")
        except UnicodeDecodeError as exc:
            raise ConversionError(
                "Text input is not valid UTF-8. Convert it to UTF-8 before "
                "using this operation; the source file was not changed."
            ) from exc

    @staticmethod
    def _markdown_to_text(source: str) -> str:
        """Remove common Markdown decoration; raw HTML is never executed."""
        output: list[str] = []
        in_fence = False
        fence_char = ""
        fence_length = 0
        fence_pattern = re.compile(
            r"^(" + re.escape(_TICK) + r"{3,}|~{3,})"
        )
        inline_code_pattern = re.compile(
            r"(?<!" + re.escape(_TICK) + r")"
            + re.escape(_TICK) + r"([^" + re.escape(_TICK) + r"]+)"
            + re.escape(_TICK) + r"(?!"
            + re.escape(_TICK) + r")"
        )
        for line in source.splitlines():
            stripped = line.lstrip()
            fence = fence_pattern.match(stripped)
            if fence:
                marker = fence.group(1)
                if not in_fence:
                    in_fence = True
                    fence_char = marker[0]
                    fence_length = len(marker)
                elif marker[0] == fence_char and len(marker) >= fence_length:
                    in_fence = False
                continue
            if in_fence:
                output.append(line)
                continue

            line = _MARKDOWN_LINK.sub(
                lambda match: (
                    match.group(1)
                    if match.group(0).startswith("!")
                    else f"{match.group(1)} ({match.group(2)})"
                ),
                line,
            )
            line = _MARKDOWN_HEADING.sub("", line)
            line = re.sub(r"^\s{0,3}>\s?", "", line)
            line = _MARKDOWN_LIST.sub("", line)
            line = _MARKDOWN_HTML.sub("", line)
            line = re.sub(r"(?<!\\)(\*\*|__|~~)(.*?)\1", r"\2", line)
            line = re.sub(r"(?<!\*)(?<!\*)\*([^*]+)\*(?!\*)", r"\1", line)
            line = inline_code_pattern.sub(r"\1", line)
            if re.fullmatch(r"\s*(?:-{3,}|_{3,}|\*{3,})\s*", line):
                output.append("")
            else:
                output.append(line)
        return "\n".join(output).rstrip() + ("\n" if output else "")

    @staticmethod
    def _text_to_markdown(source: str) -> str:
        longest = max(
            (len(match.group(0)) for match in re.finditer(re.escape(_TICK) + "+", source)),
            default=0,
        )
        fence = _TICK * max(3, longest + 1)
        body = source
        if body and not body.endswith(("\\n", "\\r")):
            body += "\\n"
        return f"{fence}text\\n{body}{fence}\\n"

    @staticmethod
    def _csv_rows(source: str, request: ConversionRequest) -> list[list[str]]:
        stream = StringIO(source, newline="")
        try:
            reader = csv.reader(stream, strict=True)
            rows: list[list[str]] = []
            for index, row in enumerate(reader, start=1):
                if index > MAX_CSV_ROWS:
                    raise ConversionError(
                        f"CSV exceeds the {MAX_CSV_ROWS:,}-row processing limit"
                    )
                if len(row) > MAX_CSV_COLUMNS:
                    raise ConversionError(
                        f"CSV row {index} exceeds the {MAX_CSV_COLUMNS:,}-column limit"
                    )
                rows.append(row)
                if index % 1000 == 0:
                    TextConversionEngine._check_cancel(request)
            return rows
        except ConversionError:
            raise
        except (csv.Error, UnicodeError, ValueError) as exc:
            raise ConversionError("CSV input is malformed or exceeds a cell limit") from exc

    @staticmethod
    def _csv_to_tsv(rows: list[list[str]]) -> str:
        stream = StringIO(newline="")
        writer = csv.writer(
            stream,
            delimiter="\t",
            quotechar='"',
            quoting=csv.QUOTE_MINIMAL,
            lineterminator="\n",
        )
        writer.writerows(rows)
        return stream.getvalue()

    @staticmethod
    def _markdown_cell(value: str) -> str:
        return (
            value.replace("\\", "\\\\")
            .replace("|", "\\|")
            .replace("\r\n", "<br>")
            .replace("\n", "<br>")
            .replace("\r", "<br>")
        )

    @classmethod
    def _csv_to_markdown(cls, rows: list[list[str]]) -> str:
        if not rows:
            return ""
        column_count = max((len(row) for row in rows), default=0)
        if column_count == 0:
            return ""
        normalized = [row + [""] * (column_count - len(row)) for row in rows]
        header = normalized[0]
        separator = ["---"] * column_count
        body = normalized[1:]

        def render(row: Iterable[str]) -> str:
            return "| " + " | ".join(cls._markdown_cell(cell) for cell in row) + " |"

        return "\n".join(
            [render(header), render(separator), *(render(row) for row in body)]
        ) + "\n"

    def convert(self, request: ConversionRequest) -> ConversionResult:
        source_format = request.input_format
        target_format = request.output_format
        if source_format not in self.supported_input_formats:
            raise ConversionError(f"Unsupported text input format: {source_format}")
        if target_format not in self.supported_output_formats:
            raise ConversionError(f"Unsupported text output format: {target_format}")
        if source_format == target_format:
            raise ConversionError("Source and output formats are identical")
        if request.additional_input_paths:
            raise ConversionError("Text conversion accepts exactly one input file")
        if request.options:
            raise ConversionError(
                "Text conversion has no optional settings; unknown settings were supplied"
            )

        self._check_cancel(request)
        source = self._read_utf8(request.input_path)
        self._check_cancel(request)

        if source_format == "txt" and target_format == "md":
            output = self._text_to_markdown(source)
        elif source_format == "txt" and target_format == "csv":
            stream = StringIO(newline="")
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["text"])
            for index, line in enumerate(source.splitlines(), start=1):
                writer.writerow([line])
                if index % 1000 == 0:
                    self._check_cancel(request)
            output = stream.getvalue()
        elif source_format == "md" and target_format == "txt":
            output = self._markdown_to_text(source)
        elif source_format == "csv" and target_format == "txt":
            output = self._csv_to_tsv(self._csv_rows(source, request))
        elif source_format == "csv" and target_format == "md":
            output = self._csv_to_markdown(self._csv_rows(source, request))
        else:
            raise ConversionError(
                f"The conversion {source_format.upper()} to {target_format.upper()} "
                "is not supported."
            )

        encoded = output.encode("utf-8")
        if len(encoded) > MAX_OUTPUT_BYTES:
            raise ConversionError(
                f"Converted text exceeds the {MAX_OUTPUT_BYTES // (1024 * 1024)} MiB output limit"
            )
        self._check_cancel(request)

        try:
            with request.output_path.open("xb") as output_stream:
                output_stream.write(encoded)
                output_stream.flush()
                os.fsync(output_stream.fileno())
        except FileExistsError as exc:
            raise OutputExistsError("Text output already exists") from exc
        except OSError as exc:
            raise ConversionError("Could not write the converted text output") from exc

        info = request.output_path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size != len(encoded):
            raise ConversionError("Converted text output failed its final validation")

        return ConversionResult(
            input_path=request.input_path,
            output_path=request.output_path,
            engine_id=self.engine_id,
            bytes_written=len(encoded),
        )
