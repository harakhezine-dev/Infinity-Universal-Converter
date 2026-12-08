"""Generate a native-runtime CycloneDX SBOM and a cautious license-review CSV."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any


NATIVE_SUFFIXES = {".dll", ".exe", ".pyd", ".ocx", ".sys"}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _candidate(relative: str) -> tuple[str, str, str]:
    folded = relative.casefold()
    name = Path(relative).name.casefold()

    # Classify known runtime files before directory-based Qt/PySide matching:
    # PyInstaller places some Microsoft runtime DLLs inside PySide/Shiboken
    # directories, but their actual owner is Microsoft, not Qt.
    if name == "iuc.exe":
        return (
            "IUC application plus PyInstaller bootloader",
            "Proprietary application; PyInstaller bootloader exception applies",
            "manual-review-required",
        )
    if name.startswith(("api-ms-win-", "ext-ms-win-")):
        return (
            "Microsoft Windows API-set forwarder",
            "Microsoft Windows system/API-set component; verify exact source and redistribution scope",
            "microsoft-system-component-review-required",
        )
    if name.startswith(("libcrypto-3", "libssl-3")):
        return (
            "OpenSSL shared runtime",
            "Apache-2.0; verify exact OpenSSL binary version and matching upstream license text",
            "openssl-version-and-license-review-required",
        )
    if name == "libffi-8.dll":
        return (
            "libffi shared runtime",
            "MIT; reconcile with the exact Python distribution license bundle",
            "python-distribution-license-review-required",
        )
    if name in {"python3.dll", "python312.dll"}:
        return (
            "CPython runtime",
            "Python Software Foundation License 2.0 and applicable Microsoft Distributable Code terms",
            "python-runtime-license-review-required",
        )
    if name == "sqlite3.dll":
        return (
            "SQLite runtime",
            "Public Domain; verify exact runtime provenance and recorded version",
            "public-domain-provenance-review-required",
        )
    if name == "ucrtbase.dll" or name.startswith(("vcruntime", "msvcp")):
        return (
            "Microsoft Visual C++ runtime",
            "Microsoft Distributable Code / applicable Microsoft redistributable terms",
            "microsoft-redistributable-review-required",
        )
    if name.startswith("qt6") or "\\qt\\plugins\\" in folded or "/qt/plugins/" in folded:
        return (
            "Qt framework or plugin",
            "LGPL-3.0-only selected for eligible modules; GPL-only modules excluded",
            "module-specific-review-required",
        )
    if "pyside6" in folded:
        return (
            "PySide6 binding extension",
            "LGPL-3.0-only selected option; upstream metadata also lists GPL alternatives",
            "package-and-file-review-required",
        )
    if "shiboken6" in folded:
        return (
            "Shiboken6 binding extension",
            "LGPL-3.0-only selected option; upstream metadata also lists GPL alternatives",
            "package-and-file-review-required",
        )
    if "pdfium" in folded:
        return (
            "PDFium native runtime",
            "BSD-style PDFium license plus bundled dependency licenses",
            "wheel-notice-reconciliation-required",
        )
    if "tesseract.exe" in name:
        return ("Tesseract OCR", "Apache-2.0", "source-and-binary-review-required")
    if "ocr_runtime" in folded or "tessdata" in folded:
        return (
            "OCR native dependency or data runtime",
            "Tesseract/Leptonica and dependency-specific notices",
            "file-level-review-required",
        )
    if name.endswith(".pyd"):
        return (
            "Python native extension",
            "Resolve from exact owning wheel and its bundled license files",
            "distribution-owner-review-required",
        )
    return (
        "Unclassified native runtime",
        "No automatic license conclusion",
        "unmapped",
    )

def create_native_sbom(
    manifest_path: Path,
    runtime_root: Path,
    sbom_path: Path,
    review_csv_path: Path,
) -> dict[str, Any]:
    manifest_path = Path(manifest_path)
    runtime_root = Path(runtime_root)
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise RuntimeError("Runtime SHA-256 manifest is missing or unsafe")
    if runtime_root.is_symlink() or not runtime_root.is_dir():
        raise RuntimeError("Frozen runtime directory is missing or unsafe")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Runtime SHA-256 manifest is invalid") from exc

    if not isinstance(manifest, dict) or manifest.get("architecture") != "windows-x64":
        raise RuntimeError("Unsupported runtime manifest architecture")
    entries = manifest.get("files")
    native_paths = manifest.get("native_files")
    if not isinstance(entries, list) or not isinstance(native_paths, list) or not native_paths:
        raise RuntimeError("Runtime manifest does not contain a native-file inventory")

    by_path: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise RuntimeError("Runtime manifest file entry is invalid")
        relative = entry.get("path")
        digest = entry.get("sha256")
        size = entry.get("size_bytes")
        if (
            not isinstance(relative, str)
            or relative.startswith("/")
            or "\\" in relative
            or any(part in {"", ".", ".."} for part in relative.split("/"))
            or not isinstance(digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or not isinstance(size, int)
            or size < 0
            or relative in by_path
        ):
            raise RuntimeError("Runtime manifest contains an unsafe or duplicate entry")
        by_path[relative] = entry

    components: list[dict[str, Any]] = []
    rows: list[dict[str, str]] = []
    for relative in sorted(native_paths, key=str.casefold):
        if relative not in by_path:
            raise RuntimeError(f"Native file is absent from runtime manifest: {relative}")
        entry = by_path[relative]
        path = runtime_root.joinpath(*relative.split("/"))
        if path.is_symlink() or not path.is_file():
            raise RuntimeError(f"Native runtime file is missing or unsafe: {relative}")
        actual_hash = _sha256(path)
        if actual_hash != entry["sha256"] or path.stat().st_size != entry["size_bytes"]:
            raise RuntimeError(f"Native runtime file does not match its manifest: {relative}")
        if path.suffix.casefold() not in NATIVE_SUFFIXES:
            raise RuntimeError(f"Runtime manifest marks a non-native file as native: {relative}")

        kind, license_candidate, status = _candidate(relative)
        components.append(
            {
                "type": "file",
                "name": relative,
                "hashes": [{"alg": "SHA-256", "content": actual_hash}],
                "properties": [
                    {"name": "iuc:componentClass", "value": kind},
                    {"name": "iuc:licenseCandidate", "value": license_candidate},
                    {"name": "iuc:licenseReviewStatus", "value": status},
                    {"name": "iuc:sourceCommit", "value": str(manifest.get("source_commit", "unknown"))},
                ],
            }
        )
        rows.append(
            {
                "path": relative,
                "sha256": actual_hash,
                "size_bytes": str(entry["size_bytes"]),
                "component_class": kind,
                "license_candidate_not_conclusion": license_candidate,
                "review_status": status,
            }
        )

    source_commit = str(manifest.get("source_commit", "unknown"))
    bom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {
            "component": {
                "type": "application",
                "name": "Infinity Universal Converter Windows runtime",
                "version": str(manifest.get("version", "unknown")),
                "properties": [
                    {"name": "iuc:sourceCommit", "value": source_commit},
                    {"name": "iuc:licenseMappingVerified", "value": "false"},
                    {"name": "iuc:redistributionCleared", "value": "false"},
                ],
            }
        },
        "components": components,
    }
    sbom_path = Path(sbom_path)
    sbom_path.parent.mkdir(parents=True, exist_ok=True)
    sbom_path.write_text(
        json.dumps(bom, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    review_csv_path = Path(review_csv_path)
    review_csv_path.parent.mkdir(parents=True, exist_ok=True)
    with review_csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "path",
                "sha256",
                "size_bytes",
                "component_class",
                "license_candidate_not_conclusion",
                "review_status",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    return {
        "native_file_count": len(components),
        "source_commit": source_commit,
        "license_mapping_verified": False,
        "redistribution_cleared": False,
        "sbom": sbom_path.name,
        "review_inventory": review_csv_path.name,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--runtime-root", type=Path, required=True)
    parser.add_argument("--sbom", type=Path, required=True)
    parser.add_argument("--review-csv", type=Path, required=True)
    args = parser.parse_args()
    result = create_native_sbom(
        args.manifest,
        args.runtime_root,
        args.sbom,
        args.review_csv,
    )
    print(
        f"Generated native SBOM for {result['native_file_count']} binaries. "
        "License mapping remains pending review."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
