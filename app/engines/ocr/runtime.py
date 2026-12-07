"""Resolve the bundled, offline Tesseract runtime."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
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

        descriptor: int | None = None
        try:
            descriptor = os.open(
                manifest_path,
                os.O_RDONLY
                | getattr(os, "O_BINARY", 0)
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0),
            )
            opened = os.fstat(descriptor)
            if (
                not stat.S_ISREG(opened.st_mode)
                or opened.st_size > 1024 * 1024
                or opened.st_size != manifest_info.st_size
                or (opened.st_dev, opened.st_ino) != (manifest_info.st_dev, manifest_info.st_ino)
            ):
                raise ConversionError("The OCR runtime manifest changed or is oversized")
            with os.fdopen(descriptor, "rb") as stream:
                descriptor = None
                manifest_raw = stream.read(1024 * 1024 + 1)
                after = os.fstat(stream.fileno())
            if (
                len(manifest_raw) > 1024 * 1024
                or len(manifest_raw) != opened.st_size
                or (after.st_dev, after.st_ino) != (opened.st_dev, opened.st_ino)
                or after.st_size != opened.st_size
            ):
                raise ConversionError("The OCR runtime manifest changed while being read")
            manifest = json.loads(manifest_raw.decode("utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ConversionError("The bundled OCR runtime manifest is invalid") from exc
        finally:
            if descriptor is not None:
                os.close(descriptor)

        if not isinstance(manifest, dict) or manifest.get("runtime") != "tesseract":
            raise ConversionError("The bundled OCR runtime manifest is unsupported")
        if manifest.get("version") != "5.5.5":
            raise ConversionError("The bundled OCR runtime version is not approved")
        if manifest.get("architecture") != "x64":
            raise ConversionError("The bundled OCR runtime architecture is not supported")

        model_variants = manifest.get("model_variants")
        if model_variants != {"eng": "fast", "mya": "best", "osd": "fast"}:
            raise ConversionError("The bundled OCR language model variants are not approved")

        files = manifest.get("files")
        if not isinstance(files, dict):
            raise ConversionError("The OCR runtime manifest does not list its files")

        required_files = {
            "tesseract.exe",
            "tessdata/eng.traineddata",
            "tessdata/mya.traineddata",
            "tessdata/osd.traineddata",
            "tessdata/configs/pdf",
            "tessdata/configs/txt",
        }
        if not required_files.issubset(files):
            raise ConversionError("The OCR runtime manifest omits required executable or language files")
        if not isinstance(manifest.get("languages"), list) or not {"eng", "mya"}.issubset(
            set(manifest["languages"])
        ):
            raise ConversionError("The OCR runtime manifest does not include both required languages")

        actual_files: set[str] = set()
        for item in root.rglob("*"):
            try:
                item_info = item.lstat()
            except OSError as exc:
                raise ConversionError("The OCR runtime changed during validation") from exc
            if (
                getattr(item_info, "st_file_attributes", 0) & reparse_flag
                or stat.S_ISLNK(item_info.st_mode)
            ):
                raise ConversionError("The OCR runtime contains a symbolic link or reparse point")
            if stat.S_ISDIR(item_info.st_mode):
                continue
            if not stat.S_ISREG(item_info.st_mode):
                raise ConversionError("The OCR runtime contains a special filesystem entry")
            relative = item.relative_to(root).as_posix()
            if relative != "runtime-manifest.json":
                actual_files.add(relative)

        if actual_files != set(files):
            raise ConversionError("The OCR runtime file set does not match its signed build manifest")

        for filename, expected in files.items():
            if (
                not isinstance(filename, str)
                or "\\" in filename
                or ":" in filename
                or filename.startswith("/")
                or filename == "runtime-manifest.json"
            ):
                raise ConversionError("The OCR runtime manifest contains an unsafe relative path")
            parts = PurePosixPath(filename).parts
            if not parts or any(part in {"", ".", ".."} for part in parts):
                raise ConversionError("The OCR runtime manifest contains a path traversal entry")
            if not isinstance(expected, dict):
                raise ConversionError(f"The OCR runtime manifest entry is invalid: {filename}")
            digest = expected.get("sha256")
            expected_size = expected.get("size")
            if (
                not isinstance(digest, str)
                or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest.lower())
                or isinstance(expected_size, bool)
                or not isinstance(expected_size, int)
                or expected_size < 0
            ):
                raise ConversionError(f"The OCR runtime manifest entry is invalid: {filename}")
            item_path = root.joinpath(*parts)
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
    """Hash one regular file without following a symbolic link/reparse point."""
    path = Path(path)
    try:
        before = path.lstat()
    except OSError as exc:
        raise ConversionError("The OCR runtime file cannot be inspected") from exc
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    if (
        not stat.S_ISREG(before.st_mode)
        or getattr(before, "st_file_attributes", 0) & reparse_flag
    ):
        raise ConversionError("The OCR runtime file is not a regular non-link file")

    flags = (
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    descriptor: int | None = None
    try:
        descriptor = os.open(path, flags)
        opened = os.fstat(descriptor)
        if (
            not stat.S_ISREG(opened.st_mode)
            or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino)
            or opened.st_size != before.st_size
            or getattr(opened, "st_mtime_ns", None) != getattr(before, "st_mtime_ns", None)
        ):
            raise ConversionError("The OCR runtime file changed while being opened")
        digest = hashlib.sha256()
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = None
            while True:
                block = stream.read(1024 * 1024)
                if not block:
                    break
                digest.update(block)
            after = os.fstat(stream.fileno())
        if (
            (after.st_dev, after.st_ino) != (opened.st_dev, opened.st_ino)
            or after.st_size != opened.st_size
            or getattr(after, "st_mtime_ns", None) != getattr(opened, "st_mtime_ns", None)
        ):
            raise ConversionError("The OCR runtime file changed during integrity validation")
        return digest.hexdigest()
    except OSError as exc:
        raise ConversionError("The OCR runtime file could not be hashed safely") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)
