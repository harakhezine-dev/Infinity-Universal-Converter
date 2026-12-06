"""Resolve the bundled, offline Tesseract runtime."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.errors import ConversionError


@dataclass(frozen=True, slots=True)
class TesseractRuntime:
    """Absolute paths to one immutable Tesseract runtime bundle."""

    root: Path
    executable: Path
    tessdata: Path
    manifest: dict[str, Any]

    @classmethod
    def resolve(cls) -> "TesseractRuntime":
        """Resolve only the application-bundled runtime; never download it."""
        frozen_root = getattr(sys, "_MEIPASS", None)
        if frozen_root:
            root = Path(frozen_root) / "ocr_runtime"
        else:
            project_root = Path(__file__).resolve().parents[3]
            root = project_root / "build" / "windows" / "ocr-runtime"
        return cls.from_root(root)

    @classmethod
    def from_root(cls, root: Path) -> "TesseractRuntime":
        root = Path(root)
        executable = root / "tesseract.exe"
        tessdata = root / "tessdata"
        manifest_path = root / "runtime-manifest.json"

        try:
            root_info = root.lstat()
            executable_info = executable.lstat()
            tessdata_info = tessdata.lstat()
            manifest_info = manifest_path.lstat()
        except OSError as exc:
            raise ConversionError(
                "The offline OCR runtime is not installed in this application package"
            ) from exc

        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        if (
            not stat.S_ISDIR(root_info.st_mode)
            or getattr(root_info, "st_file_attributes", 0) & reparse_flag
            or not stat.S_ISREG(executable_info.st_mode)
            or getattr(executable_info, "st_file_attributes", 0) & reparse_flag
            or not stat.S_ISDIR(tessdata_info.st_mode)
            or getattr(tessdata_info, "st_file_attributes", 0) & reparse_flag
            or not stat.S_ISREG(manifest_info.st_mode)
            or getattr(manifest_info, "st_file_attributes", 0) & reparse_flag
        ):
            raise ConversionError("The bundled OCR runtime contains an unsafe filesystem entry")

        try:
            manifest_raw = manifest_path.read_bytes()
            if len(manifest_raw) > 1024 * 1024:
                raise ConversionError("The OCR runtime manifest is oversized")
            manifest = json.loads(manifest_raw.decode("utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ConversionError("The bundled OCR runtime manifest is invalid") from exc

        if not isinstance(manifest, dict) or manifest.get("runtime") != "tesseract":
            raise ConversionError("The bundled OCR runtime manifest is unsupported")
        if manifest.get("version") != "5.5.5":
            raise ConversionError("The bundled OCR runtime version is not approved")
        if manifest.get("architecture") != "x64":
            raise ConversionError("The bundled OCR runtime architecture is not supported")

        files = manifest.get("files")
        if not isinstance(files, dict):
            raise ConversionError("The OCR runtime manifest does not list its files")

        for filename in ("tesseract.exe", "tessdata/eng.traineddata", "tessdata/mya.traineddata"):
            expected = files.get(filename)
            if not isinstance(expected, dict):
                raise ConversionError(f"The OCR runtime manifest omits {filename}")
            digest = expected.get("sha256")
            expected_size = expected.get("size")
            if (
                not isinstance(digest, str)
                or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest.lower())
                or isinstance(expected_size, bool)
                or not isinstance(expected_size, int)
                or expected_size <= 0
            ):
                raise ConversionError(f"The OCR runtime manifest entry is invalid: {filename}")
            item_path = root / Path(filename)
            try:
                item_info = item_path.lstat()
                if (
                    not stat.S_ISREG(item_info.st_mode)
                    or getattr(item_info, "st_file_attributes", 0) & reparse_flag
                    or item_info.st_size != expected_size
                ):
                    raise ConversionError(f"The bundled OCR runtime file is invalid: {filename}")
                calculated = _sha256_file(item_path)
            except OSError as exc:
                raise ConversionError(f"The bundled OCR runtime file is missing: {filename}") from exc
            if calculated != digest.lower():
                raise ConversionError(f"The bundled OCR runtime file failed integrity validation: {filename}")

        return cls(root=root, executable=executable, tessdata=tessdata, manifest=manifest)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()
