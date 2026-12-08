"""Load the application-bundled Myanmar font family into Qt without system installation."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import stat
import sys
from pathlib import Path

from PySide6.QtGui import QFontDatabase

# SHA-256 pins for the unmodified Pyidaungsu 2.5.3 fonts used by the OCR
# reference corpus. The package builder verifies Git blob IDs as well.
BUNDLED_FONT_FILES = {
    "regular": (
        "Pyidaungsu-2.5.3_Regular.ttf",
        "df7106c15da76f6a24c10821b43da51f54961f6bc6791fb1fcf21c6c60bb2e10",
        "Pyidaungsu",
    ),
    "bold": (
        "Pyidaungsu-2.5.3_Bold.ttf",
        "6fd7f1d3f70c5cb9f663d46d7a940e18c2e9247acbed70ac8612239621586d8b",
        "Pyidaungsu",
    ),
    "numbers": (
        "Pyidaungsu-2.5.3_Numbers.ttf",
        "164c856f4a0637d51344b900d973de634a7e2e730734b131d2a9757a9ab6aeac",
        "Pyidaungsu Numbers",
    ),
}
_MAX_FONT_BYTES = 5 * 1024 * 1024
_LOGGER = logging.getLogger("infinity_converter")
_REPARSE_FLAG = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def resolve_bundled_font_directory() -> Path:
    """Resolve only an application-owned bundled font directory."""
    frozen_root = getattr(sys, "_MEIPASS", None)
    if frozen_root:
        candidates = (Path(frozen_root) / "fonts",)
    else:
        root = Path(__file__).resolve().parents[2]
        candidates = (
            root / "build" / "windows" / "runtime-fonts",
            root / "tests" / "assets" / "ocr" / "fonts",
        )
    for candidate in candidates:
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            continue
        if (
            stat.S_ISDIR(info.st_mode)
            and not getattr(info, "st_file_attributes", 0) & _REPARSE_FLAG
        ):
            return candidate
    raise RuntimeError("The bundled Pyidaungsu font directory is missing or unsafe")


def _sha256_regular_file(path: Path) -> str:
    """Hash one pinned regular font file through a no-follow file descriptor."""
    try:
        before = path.lstat()
        if (
            not stat.S_ISREG(before.st_mode)
            or getattr(before, "st_file_attributes", 0) & _REPARSE_FLAG
            or not before.st_ino
            or not 0 < before.st_size <= _MAX_FONT_BYTES
        ):
            raise RuntimeError(f"Bundled font is not a safe regular file: {path}")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, "rb") as stream:
            opened = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(opened.st_mode)
                or not opened.st_ino
                or (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino)
                or before.st_size != opened.st_size
                or before.st_mtime_ns != opened.st_mtime_ns
            ):
                raise RuntimeError(f"Bundled font changed while opening: {path}")
            digest = hashlib.sha256()
            total = 0
            while True:
                chunk = stream.read(256 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > _MAX_FONT_BYTES:
                    raise RuntimeError(f"Bundled font exceeds its size limit: {path}")
                digest.update(chunk)
            after = os.fstat(stream.fileno())
            if (
                (opened.st_dev, opened.st_ino) != (after.st_dev, after.st_ino)
                or opened.st_size != after.st_size
                or opened.st_mtime_ns != after.st_mtime_ns
                or total != after.st_size
            ):
                raise RuntimeError(f"Bundled font changed while hashing: {path}")
        return digest.hexdigest()
    except RuntimeError:
        raise
    except OSError as exc:
        raise RuntimeError(f"Could not safely read bundled font: {path}") from exc


def _verify_runtime_font_manifest(font_directory: Path) -> None:
    """Verify the generated runtime manifest and reject unexpected font files."""
    manifest_path = font_directory / "runtime-font-manifest.json"
    try:
        before = manifest_path.lstat()
    except FileNotFoundError:
        if getattr(sys, "_MEIPASS", None):
            raise RuntimeError("The packaged Pyidaungsu runtime manifest is missing")
        # A source checkout may load the pinned OCR fixture fonts directly.
        return

    if (
        not stat.S_ISREG(before.st_mode)
        or getattr(before, "st_file_attributes", 0) & _REPARSE_FLAG
        or before.st_size <= 0
        or before.st_size > 64 * 1024
    ):
        raise RuntimeError("The bundled font manifest is not a safe regular file")

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(manifest_path, flags)
        with os.fdopen(descriptor, "rb") as stream:
            opened = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(opened.st_mode)
                or (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino)
                or before.st_size != opened.st_size
            ):
                raise RuntimeError("The bundled font manifest changed while opening")
            payload = stream.read(64 * 1024 + 1)
            after = os.fstat(stream.fileno())
            if (
                len(payload) > 64 * 1024
                or (opened.st_dev, opened.st_ino) != (after.st_dev, after.st_ino)
                or opened.st_size != after.st_size
                or len(payload) != after.st_size
            ):
                raise RuntimeError("The bundled font manifest changed while reading")
    except OSError as exc:
        raise RuntimeError("Could not safely read the bundled font manifest") from exc

    try:
        manifest = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("The bundled font manifest is invalid") from exc
    if (
        not isinstance(manifest, dict)
        or manifest.get("runtime") != "pyidaungsu-fonts"
        or manifest.get("version") != "2.5.3"
        or manifest.get("license") != "OFL-1.1"
        or manifest.get("system_installation") is not False
        or not isinstance(manifest.get("fonts"), list)
    ):
        raise RuntimeError("The bundled font manifest metadata is unsupported")

    records = manifest["fonts"]
    expected_files = {item[0] for item in BUNDLED_FONT_FILES.values()}
    if len(records) != len(expected_files):
        raise RuntimeError("The bundled font manifest does not contain all required faces")
    by_name = {}
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("file"), str):
            raise RuntimeError("The bundled font manifest contains an invalid entry")
        name = record["file"]
        if name in by_name:
            raise RuntimeError("The bundled font manifest contains duplicate file entries")
        by_name[name] = record
    if set(by_name) != expected_files:
        raise RuntimeError("The bundled font manifest contains unexpected font files")

    directory_entries = {entry.name for entry in font_directory.iterdir()}
    if directory_entries != expected_files | {"runtime-font-manifest.json"}:
        raise RuntimeError("The bundled font directory contains unexpected files")

    for role, (filename, expected_sha256, expected_family) in BUNDLED_FONT_FILES.items():
        record = by_name[filename]
        if (
            record.get("family") != expected_family
            or record.get("sha256") != expected_sha256
            or not isinstance(record.get("size_bytes"), int)
            or record.get("size_bytes") <= 0
        ):
            raise RuntimeError(f"The bundled font manifest entry is invalid: {filename}")


def load_bundled_fonts(application=None) -> dict[str, str]:
    """Load and integrity-check Regular, Bold and Myanmar Numbers font faces.

    Fonts are registered with the running Qt process only. They are never
    installed into the Windows system font directory or written to the registry.
    """
    if application is None:
        from PySide6.QtWidgets import QApplication

        application = QApplication.instance()
    if application is None:
        raise RuntimeError("A QApplication is required before loading bundled fonts")

    if application.property("iucBundledFontsLoaded") is True:
        stored = str(application.property("iucBundledFontFamilies") or "")
        return dict(
            item.split("=", 1) for item in stored.split(";") if "=" in item
        )

    font_directory = resolve_bundled_font_directory()
    _verify_runtime_font_manifest(font_directory)
    loaded: dict[str, str] = {}
    for role, (filename, expected_sha256, expected_family) in BUNDLED_FONT_FILES.items():
        font_path = font_directory / filename
        if _sha256_regular_file(font_path) != expected_sha256:
            raise RuntimeError(f"Bundled font integrity check failed: {filename}")
        font_id = QFontDatabase.addApplicationFont(str(font_path))
        if font_id < 0:
            raise RuntimeError(f"Qt could not load bundled font: {filename}")
        families = QFontDatabase.applicationFontFamilies(font_id)
        if not families or expected_family.casefold() not in {
            family.casefold() for family in families
        }:
            raise RuntimeError(f"Bundled font family metadata is unexpected: {filename}")
        if _sha256_regular_file(font_path) != expected_sha256:
            raise RuntimeError(f"Bundled font changed while Qt was loading it: {filename}")
        loaded[role] = expected_family

    application.setProperty("iucBundledFontFamilies", ";".join(
        f"{role}={family}" for role, family in loaded.items()
    ))
    _LOGGER.info(
        "Loaded bundled Pyidaungsu 2.5.3 runtime fonts: %s",
        ", ".join(sorted(loaded.values())),
    )
    application.setProperty("iucBundledFontsLoaded", True)
    return loaded
