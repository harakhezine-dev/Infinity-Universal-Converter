"""Prepare reproducible Windows packaging resources."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import ssl
import stat
import sys
import tomllib
from importlib import metadata
from pathlib import Path, PurePosixPath


ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = ROOT / "build" / "windows"
LICENSE_DIR = BUILD_DIR / "third_party_licenses"
RUNTIME_DISTRIBUTIONS = (
    "PySide6_Essentials",
    "shiboken6",
    "Pillow",
    "pypdf",
    "cryptography",
    "cffi",
    "pycparser",
    "pypdfium2",
)
LICENSE_MARKERS = ("license", "licence", "copying", "copyright", "notice")
QT_LICENSE_SOURCE_COMMIT = "cc4fe1ac462bd3ad3c81a07234baf7d9541ee871"
QT_LICENSE_FILES = {
    "LGPL-3.0-only.txt": "8975c56b0632c2f9645d175b37f318cbd77b8c7a1a05ac181e245aef95ea3b7d",
    "GPL-2.0-only.txt": "0ddb74d2254c2beeed143b0e6868a24af6723f96040a8ccc4d844452daf4f00f",
    "GPL-3.0-only.txt": "4c03aab353e6590c1cbedcce083466b80934dd40156d3e04be0bc3bef8bd70a2",
}
SELECTED_QT_LICENSE = "LGPL-3.0-only.txt"
EXPECTED_CPYTHON_OPENSSL_VERSION = "3.0.16"
EXPECTED_CRYPTOGRAPHY_OPENSSL_VERSION = "4.1.1"

# Git blob SHA-1s and SHA-256 digests for the unmodified Pyidaungsu 2.5.3
# fonts. The source copies are also used to render synthetic OCR fixtures.
PYIDAUNGSU_FONTS = {
    "Pyidaungsu-2.5.3_Regular.ttf": {
        "git_blob_sha1": "fbea7504343083ae069bbb42f2b0e8b6d944534f",
        "sha256": "df7106c15da76f6a24c10821b43da51f54961f6bc6791fb1fcf21c6c60bb2e10",
        "family": "Pyidaungsu",
        "style": "Regular",
    },
    "Pyidaungsu-2.5.3_Bold.ttf": {
        "git_blob_sha1": "87f2f157fcd5744727d2fc1855bdf0d8afc0799e",
        "sha256": "6fd7f1d3f70c5cb9f663d46d7a940e18c2e9247acbed70ac8612239621586d8b",
        "family": "Pyidaungsu",
        "style": "Bold",
    },
    "Pyidaungsu-2.5.3_Numbers.ttf": {
        "git_blob_sha1": "0057b0b0e23d7f2de69245aa67f312750bfa5731",
        "sha256": "164c856f4a0637d51344b900d973de634a7e2e730734b131d2a9757a9ab6aeac",
        "family": "Pyidaungsu Numbers",
        "style": "Regular",
    },
}
PYIDAUNGSU_NOTICE_FILES = (
    ("tests/assets/ocr/fonts/NOTICE.md", "NOTICE.md"),
    ("tests/assets/ocr/fonts/OFL-1.1.txt", "OFL-1.1.txt"),
    ("tests/assets/ocr/FONT-NOTICES.md", "FONT-NOTICES.md"),
    ("tests/assets/ocr/OFL.txt", "OFL.txt"),
)


def project_version() -> str:
    """Read and validate the version from the project configuration."""
    with (ROOT / "pyproject.toml").open("rb") as stream:
        project = tomllib.load(stream)["project"]
    version = str(project["version"])
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"Unsupported release version format: {version!r}")
    return version


def create_icon() -> Path:
    """Render the repository SVG into a multi-resolution Windows ICO."""
    from io import BytesIO

    from PIL import Image as PillowImage
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(["IUC-build-assets"])
    svg_path = ROOT / "app" / "assets" / "iuc.svg"
    if not svg_path.is_file():
        raise FileNotFoundError(f"Application SVG icon not found: {svg_path}")

    renderer = QSvgRenderer(str(svg_path))
    if not renderer.isValid():
        raise RuntimeError("The application SVG icon is invalid")

    image = QImage(1024, 1024, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        renderer.render(painter)
    finally:
        painter.end()

    buffer = QBuffer()
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
        raise RuntimeError("Could not allocate an in-memory PNG buffer")
    try:
        if not image.save(buffer, "PNG"):
            raise RuntimeError("Could not render the SVG icon to PNG")
        png_data = bytes(buffer.data())
    finally:
        buffer.close()

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    icon_path = BUILD_DIR / "IUC.ico"
    with PillowImage.open(BytesIO(png_data)) as rendered:
        rendered.save(
            icon_path,
            format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
    return icon_path


def create_version_resource(version: str) -> Path:
    """Generate PyInstaller's Windows executable version resource."""
    version_tuple = tuple(int(item) for item in version.split(".")) + (0,)
    version_info = f'''# UTF-8 version resource generated from pyproject.toml.
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={version_tuple},
    prodvers={version_tuple},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
          StringStruct('CompanyName', 'Aung Myint Mo'),
          StringStruct('FileDescription', 'Infinity Universal Converter'),
          StringStruct('FileVersion', '{version}'),
          StringStruct('InternalName', 'IUC'),
          StringStruct('LegalCopyright', 'Copyright (c) Aung Myint Mo'),
          StringStruct('OriginalFilename', 'IUC.exe'),
          StringStruct('ProductName', 'Infinity Universal Converter'),
          StringStruct('ProductVersion', '{version}')
        ]
      )
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
'''
    output = BUILD_DIR / "version_info.txt"
    output.write_text(version_info, encoding="utf-8", newline="\n")
    return output


def _safe_relative_path(value: str) -> PurePosixPath:
    relative = PurePosixPath(value.replace("\\", "/"))
    if relative.is_absolute() or any(part in {"", ".", ".."} for part in relative.parts):
        raise ValueError(f"Unsafe installed distribution file path: {value!r}")
    return relative


def _git_blob_sha256(payload: bytes) -> str:
    """Return the SHA-256 Git blob ID without writing it to a repository."""
    header = f"blob {len(payload)}\0".encode("ascii")
    return hashlib.sha256(header + payload).hexdigest()


def _extract_openssl_version(binary_path: Path) -> str:
    """Read the embedded OpenSSL version string from a pinned runtime DLL."""
    payload = Path(binary_path).read_bytes()
    versions = {
        match.decode("ascii")
        for match in re.findall(
            rb"OpenSSL\s+(\d+\.\d+\.\d+)\s+[^\x00\r\n]{1,80}",
            payload,
        )
    }
    if len(versions) != 1:
        raise RuntimeError(
            f"Could not identify exactly one OpenSSL version in {binary_path}: {sorted(versions)}"
        )
    return next(iter(versions))


def _cryptography_openssl_version() -> str:
    """Return the OpenSSL version linked into the installed cryptography wheel."""
    from cryptography.hazmat.backends.openssl.backend import backend as cryptography_backend

    version_text = cryptography_backend.openssl_version_text()
    match = re.match(r"^OpenSSL\\s+(\\d+\\.\\d+\\.\\d+)\\b", version_text)
    if match is None:
        raise RuntimeError(
            f"Could not identify cryptography OpenSSL backend version: {version_text!r}"
        )
    return match.group(1)


def _distribution_binary(distribution_name: str, filename: str) -> Path:
    """Resolve one regular native binary from an installed wheel distribution."""
    distribution = metadata.distribution(distribution_name)
    matches = [
        Path(distribution.locate_file(entry))
        for entry in distribution.files or ()
        if PurePosixPath(str(entry).replace("\\", "/")).name.casefold() == filename.casefold()
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly one {filename} in {distribution_name}; found {len(matches)}"
        )
    path = matches[0]
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"Native runtime file is not a regular file: {path}")
    return path


def collect_qt_license_texts() -> list[str]:
    """Verify and copy the pinned SPDX license texts for Qt/PySide6."""
    source_root = ROOT / "licenses" / "Qt"
    target_root = LICENSE_DIR / "Qt"
    target_root.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []

    readme = source_root / "README.md"
    if not readme.is_file() or readme.is_symlink():
        raise RuntimeError("Qt license-selection notice is missing")
    shutil.copy2(readme, target_root / readme.name)
    copied.append("Qt/README.md")

    for filename, expected_blob in QT_LICENSE_FILES.items():
        source = source_root / filename
        if source.is_symlink() or not source.is_file():
            raise RuntimeError(f"Required Qt license text is missing: {filename}")
        payload = source.read_bytes()
        if _git_blob_sha256(payload) != expected_blob:
            raise RuntimeError(f"Qt license text does not match its pinned SPDX blob: {filename}")
        # Verify every upstream SPDX fixture in source control, but ship only
        # the project-selected LGPLv3 option in the Windows runtime.
        if filename != SELECTED_QT_LICENSE:
            continue
        destination = target_root / filename
        destination.write_bytes(payload)
        copied.append(destination.relative_to(LICENSE_DIR).as_posix())

    return copied


def collect_runtime_licenses() -> dict[str, object]:
    """Copy license texts shipped by the exact installed runtime wheels."""
    if LICENSE_DIR.exists():
        shutil.rmtree(LICENSE_DIR)
    LICENSE_DIR.mkdir(parents=True, exist_ok=True)

    packages: list[dict[str, object]] = []
    missing: list[str] = []
    pdfium_binary_license_count = 0

    for distribution_name in RUNTIME_DISTRIBUTIONS:
        try:
            distribution = metadata.distribution(distribution_name)
        except metadata.PackageNotFoundError as exc:
            raise RuntimeError(
                f"Required runtime distribution is not installed: {distribution_name}"
            ) from exc

        package_label = distribution.metadata.get("Name") or distribution_name
        destination_root = LICENSE_DIR / re.sub(
            r"[^A-Za-z0-9_.-]+", "_", package_label
        )
        copied: list[str] = []

        for entry in distribution.files or ():
            try:
                relative = _safe_relative_path(str(entry))
            except ValueError:
                # Ignore unsafe metadata entries. Never copy a path that could
                # escape the isolated license directory.
                continue
            folded_parts = tuple(part.casefold() for part in relative.parts)
            filename = relative.name.casefold()
            is_license = (
                any("licenses" == part or "build_licenses" in part for part in folded_parts)
                or any(marker in filename for marker in LICENSE_MARKERS)
            )
            if not is_license:
                continue

            source = Path(distribution.locate_file(entry))
            try:
                if source.is_symlink() or not source.is_file():
                    continue
                source_root = Path(distribution.locate_file("")).resolve()
                resolved_source = source.resolve(strict=True)
                if not resolved_source.is_relative_to(source_root):
                    raise ValueError(
                        f"Wheel license path escaped its distribution: {entry!s}"
                    )
                payload = resolved_source.read_bytes()
            except FileNotFoundError:
                continue
            except OSError:
                continue
            if not payload or b"\x00" in payload:
                continue

            target = destination_root.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
            copied.append(target.relative_to(LICENSE_DIR).as_posix())
            if distribution_name == "pypdfium2" and any(
                part in {"licenses", "build_licenses"}
                for part in folded_parts
            ):
                # Current wheels may use a LICENSES folder rather than the
                # source-tree BUILD_LICENSES name.
                pdfium_binary_license_count += 1

        packages.append(
            {
                "name": package_label,
                "version": distribution.version,
                "license_metadata": (
                    distribution.metadata.get("License-Expression")
                    or distribution.metadata.get("License", "")
                ),
                "license_files": copied,
            }
        )
        if not copied:
            missing.append(distribution_name)

    if missing:
        raise RuntimeError(
            "Could not locate license files in installed runtime wheels: "
            + ", ".join(missing)
        )

    qt_license_files = collect_qt_license_texts()

    runtime_requirements = [
        f"{package['name']}=={package['version']}" for package in packages
    ]
    runtime_requirements_path = BUILD_DIR / "runtime-dependency-requirements.txt"
    runtime_requirements_path.write_text(
        chr(10).join(runtime_requirements) + chr(10),
        encoding="utf-8",
        newline="",
    )
    if pdfium_binary_license_count == 0:
        raise RuntimeError(
            "The pypdfium2 wheel contains no recognizable bundled license directory; "
            "refusing to package PDFium without its dependency notices"
        )

    python_license_candidates = (
        Path(sys.base_prefix) / "LICENSE.txt",
        Path(sys.base_prefix) / "LICENSE",
        Path(sys.prefix) / "LICENSE.txt",
    )
    python_license = next(
        (path for path in python_license_candidates if path.is_file()),
        None,
    )
    python_license_record: str | None = None
    if python_license is not None:
        target = LICENSE_DIR / "Python" / python_license.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(python_license, target)
        python_license_record = target.relative_to(LICENSE_DIR).as_posix()

    python_openssl_version = ssl.OPENSSL_VERSION
    python_openssl_binary = next(
        (
            candidate
            for candidate in (
                Path(sys.base_prefix) / "DLLs" / "libcrypto-3.dll",
                Path(sys.base_prefix) / "libcrypto-3.dll",
            )
            if candidate.is_file() and not candidate.is_symlink()
        ),
        None,
    )
    if python_openssl_binary is None:
        raise RuntimeError("CPython libcrypto-3.dll was not found in the pinned Python installation")
    python_openssl_dll_version = _extract_openssl_version(python_openssl_binary)
    if python_openssl_dll_version != EXPECTED_CPYTHON_OPENSSL_VERSION:
        raise RuntimeError(
            f"Unexpected CPython OpenSSL DLL version: {python_openssl_dll_version}; "
            f"expected {EXPECTED_CPYTHON_OPENSSL_VERSION}"
        )
    if not python_openssl_version.startswith(f"OpenSSL {EXPECTED_CPYTHON_OPENSSL_VERSION} "):
        raise RuntimeError(
            f"Python ssl module reports {python_openssl_version}; "
            f"expected OpenSSL {EXPECTED_CPYTHON_OPENSSL_VERSION}"
        )
    python_libssl = python_openssl_binary.with_name("libssl-3.dll")
    if not python_libssl.is_file() or python_libssl.is_symlink():
        raise RuntimeError("CPython libssl-3.dll sibling runtime is missing")

    cryptography_version = metadata.version("cryptography")
    # The official Windows cryptography wheel statically links OpenSSL into its
    # native extension. It intentionally does not ship libcrypto/libssl DLLs.
    # Query the actual backend rather than incorrectly requiring shared DLLs.
    cryptography_openssl_version = _cryptography_openssl_version()
    if cryptography_openssl_version != EXPECTED_CRYPTOGRAPHY_OPENSSL_VERSION:
        raise RuntimeError(
            f"Unexpected cryptography OpenSSL backend version: "
            f"{cryptography_openssl_version}; "
            f"expected {EXPECTED_CRYPTOGRAPHY_OPENSSL_VERSION}"
        )
    cryptography_distribution = metadata.distribution("cryptography")
    cryptography_native_extensions = [
        Path(cryptography_distribution.locate_file(entry))
        for entry in cryptography_distribution.files or ()
        if PurePosixPath(str(entry).replace("\\", "/")).name.casefold().startswith("_rust")
        and PurePosixPath(str(entry).replace("\\", "/")).name.casefold().endswith(".pyd")
    ]
    if len(cryptography_native_extensions) != 1:
        raise RuntimeError(
            "Expected exactly one cryptography Windows native extension; "
            f"found {len(cryptography_native_extensions)}"
        )
    cryptography_native_extension = cryptography_native_extensions[0]
    if cryptography_native_extension.is_symlink() or not cryptography_native_extension.is_file():
        raise RuntimeError(
            f"Cryptography native extension is not a regular file: "
            f"{cryptography_native_extension}"
        )
    cryptography_shared_openssl_files = [
        entry for entry in cryptography_distribution.files or ()
        if PurePosixPath(str(entry).replace("\\", "/")).name.casefold()
        in {"libcrypto-3-x64.dll", "libssl-3-x64.dll"}
    ]
    if cryptography_shared_openssl_files:
        raise RuntimeError(
            "The pinned Windows cryptography wheel was expected to statically link "
            "OpenSSL, but separate OpenSSL DLLs were found: "
            f"{[str(item) for item in cryptography_shared_openssl_files]}"
        )

    openssl_license_source = ROOT / "licenses" / "OpenSSL" / "LICENSE.txt"
    if openssl_license_source.is_symlink() or not openssl_license_source.is_file():
        raise RuntimeError("Pinned upstream OpenSSL Apache-2.0 license text is missing")
    openssl_license_text = openssl_license_source.read_text(encoding="utf-8")
    if "Apache License" not in openssl_license_text or "Version 2.0" not in openssl_license_text:
        raise RuntimeError("OpenSSL license file is not the expected Apache License 2.0 text")
    openssl_license_target = LICENSE_DIR / "OpenSSL" / "LICENSE.txt"
    openssl_license_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(openssl_license_source, openssl_license_target)

    openssl_runtimes = [
        {
            "source": "CPython 3.12.10 runtime",
            "version": python_openssl_dll_version,
            "ssl_module_version": python_openssl_version,
            "binaries": ["libcrypto-3.dll", "libssl-3.dll"],
            "license": "Apache-2.0",
            "license_file": "OpenSSL/LICENSE.txt",
        },
        {
            "source": f"cryptography {cryptography_version} Windows wheel",
            "version": cryptography_openssl_version,
            "linkage": "statically-linked",
            "binaries": [cryptography_native_extension.name],
            "binary_sha256": hashlib.sha256(
                cryptography_native_extension.read_bytes()
            ).hexdigest(),
            "license": "Apache-2.0",
            "license_file": "OpenSSL/LICENSE.txt",
        },
    ]

    sqlite_version = sqlite3.sqlite_version
    sqlite_notice_source = ROOT / "licenses" / "SQLite" / "PUBLIC-DOMAIN-NOTICE.txt"
    if sqlite_notice_source.is_symlink() or not sqlite_notice_source.is_file():
        raise RuntimeError("SQLite public-domain notice is missing")
    sqlite_notice_target = LICENSE_DIR / "SQLite" / "PUBLIC-DOMAIN-NOTICE.txt"
    sqlite_notice_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(sqlite_notice_source, sqlite_notice_target)

    summary = {
        "runtime_distributions": packages,
        "python_license_file": python_license_record,
        "pdfium_binary_license_files": pdfium_binary_license_count,
        "all_required_wheel_license_files_found": True,
        "qt_license_text_files": qt_license_files,
        "qt_license_source_commit": QT_LICENSE_SOURCE_COMMIT,
        "qt_license_mode": "LGPL-3.0-only",
        "openssl_runtimes": openssl_runtimes,
        "sqlite_runtime": {
            "version": sqlite_version,
            "license": "Public Domain",
            "notice_file": "SQLite/PUBLIC-DOMAIN-NOTICE.txt",
        },
        "redistribution_cleared": False,
        "license_review_required": True,
    }
    (LICENSE_DIR / "license-audit.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    notice = [
        "# Third-party runtime notices",
        "",
        "This inventory was generated from the exact Windows runtime wheels used for this build.",
        "The license texts supplied by those wheels are retained under this directory.",
        "",
        "| Distribution | Version | License metadata | Copied notice files |",
        "|---|---:|---|---:|",
    ]
    for package in packages:
        license_text = str(package["license_metadata"]).replace("|", "\\|") or "See included files"
        notice.append(
            f"| {package['name']} | {package['version']} | {license_text} | "
            f"{len(package['license_files'])} |"
        )
    notice.extend(
        [
            "",
            f"PDFium bundled license files copied from the wheel: {pdfium_binary_license_count}.",
            f"Qt/PySide6 alternative license texts included: {', '.join(qt_license_files)}.",
            "Qt license mode: LGPL-3.0-only selected for eligible components. Redistribution is NOT cleared by this build.",
            f"OpenSSL {python_openssl_dll_version} (CPython shared runtime) and {cryptography_openssl_version} (cryptography statically linked Windows wheel): Apache-2.0; notice copied to OpenSSL/LICENSE.txt.",
            f"SQLite runtime {sqlite_version}: public domain; notice copied to SQLite/PUBLIC-DOMAIN-NOTICE.txt.",
            "",
            "This generated inventory is not a substitute for the release-specific legal review.",
        ]
    )
    (LICENSE_DIR / "THIRD_PARTY_NOTICES.md").write_text(
        "\n".join(notice) + "\n", encoding="utf-8", newline="\n"
    )
    return summary


def _git_blob_sha1(payload: bytes) -> str:
    """Return a Git SHA-1 blob ID for the pinned upstream font object."""
    header = f"blob {len(payload)}\0".encode("ascii")
    return hashlib.sha1(header + payload).hexdigest()


def prepare_runtime_fonts() -> dict[str, object]:
    """Prepare verified Pyidaungsu font faces and OFL notices for the app bundle."""
    source_root = ROOT / "tests" / "assets" / "ocr" / "fonts"
    runtime_root = BUILD_DIR / "runtime-fonts"
    license_root = LICENSE_DIR / "Pyidaungsu"

    if runtime_root.is_symlink():
        raise RuntimeError("The runtime font directory must not be a symlink")
    if runtime_root.exists():
        if not runtime_root.is_dir():
            raise RuntimeError("The runtime font destination is not a directory")
        shutil.rmtree(runtime_root)
    runtime_root.mkdir(parents=True, exist_ok=True)

    if license_root.is_symlink():
        raise RuntimeError("The Pyidaungsu license destination must not be a symlink")
    license_root.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, object]] = []
    for filename, expected in PYIDAUNGSU_FONTS.items():
        source = source_root / filename
        try:
            info = source.lstat()
        except OSError as exc:
            raise RuntimeError(f"Required Pyidaungsu font is missing: {filename}") from exc
        if (
            not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            or not 0 < info.st_size <= 5 * 1024 * 1024
        ):
            raise RuntimeError(f"Unsafe or oversized Pyidaungsu font: {filename}")

        payload = source.read_bytes()
        actual_blob = _git_blob_sha1(payload)
        actual_sha256 = hashlib.sha256(payload).hexdigest()
        if actual_blob != expected["git_blob_sha1"]:
            raise RuntimeError(f"Pyidaungsu upstream object mismatch: {filename}")
        if actual_sha256 != expected["sha256"]:
            raise RuntimeError(f"Pyidaungsu SHA-256 mismatch: {filename}")

        destination = runtime_root / filename
        destination.write_bytes(payload)
        records.append(
            {
                "file": filename,
                "family": expected["family"],
                "style": expected["style"],
                "size_bytes": len(payload),
                "git_blob_sha1": actual_blob,
                "sha256": actual_sha256,
            }
        )

    copied_notices: list[str] = []
    for relative_source, filename in PYIDAUNGSU_NOTICE_FILES:
        source = ROOT / relative_source
        try:
            info = source.lstat()
        except OSError as exc:
            raise RuntimeError(f"Required Pyidaungsu notice is missing: {relative_source}") from exc
        if (
            not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        ):
            raise RuntimeError(f"Unsafe Pyidaungsu license notice: {relative_source}")
        payload = source.read_bytes()
        if not payload or b"\x00" in payload:
            raise RuntimeError(f"Invalid Pyidaungsu license notice: {relative_source}")
        (license_root / filename).write_bytes(payload)
        copied_notices.append(f"Pyidaungsu/{filename}")

    manifest = {
        "runtime": "pyidaungsu-fonts",
        "version": "2.5.3",
        "architecture": "all",
        "license": "OFL-1.1",
        "system_installation": False,
        "fonts": records,
    }
    manifest_path = runtime_root / "runtime-font-manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    notice_path = LICENSE_DIR / "THIRD_PARTY_NOTICES.md"
    with notice_path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(
            "\n## Additional bundled font assets\n\n"
            "Pyidaungsu 2.5.3 Regular, Bold and Numbers are bundled unchanged "
            "for in-process Qt rendering under the SIL Open Font License 1.1. "
            "They are not installed into the Windows system font directory. "
            "Full OFL and attribution notices are included under "
            "_licenses/Pyidaungsu.\n"
        )

    audit_path = LICENSE_DIR / "license-audit.json"
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    audit["additional_runtime_assets"] = [
        {
            "name": "Pyidaungsu",
            "version": "2.5.3",
            "license": "OFL-1.1",
            "files": copied_notices,
            "fonts": records,
        }
    ]
    audit["redistribution_cleared"] = False
    audit["license_review_required"] = True
    audit_path.write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def main() -> int:
    version = project_version()
    icon = create_icon()
    version_file = create_version_resource(version)
    licenses = collect_runtime_licenses()
    runtime_fonts = prepare_runtime_fonts()

    build_manifest = {
        "product": "Infinity Universal Converter",
        "executable": "IUC.exe",
        "version": version,
        "architecture": "x86_64",
        "python": sys.version,
        "source_commit": os.environ.get("GITHUB_SHA", "local"),
        "icon_sha256": hashlib.sha256(icon.read_bytes()).hexdigest(),
        "runtime_license_packages": len(licenses["runtime_distributions"]),
        "pdfium_binary_license_files": licenses["pdfium_binary_license_files"],
        "qt_license_text_files": licenses["qt_license_text_files"],
        "qt_license_mode": licenses["qt_license_mode"],
        "redistribution_cleared": licenses["redistribution_cleared"],
        "runtime_fonts": runtime_fonts,
    }
    (BUILD_DIR / "build-info.json").write_text(
        json.dumps(build_manifest, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    print(f"Prepared IUC {version} Windows resources.")
    print(f"Icon: {icon}")
    print(f"Version resource: {version_file}")
    print(
        "Runtime license files collected; PDFium wheel notices: "
        f"{licenses['pdfium_binary_license_files']}"
    )
    print(f"Bundled Pyidaungsu font faces: {len(runtime_fonts['fonts'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
