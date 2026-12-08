"""Inventory Qt, PySide and Shiboken binaries in a frozen Windows runtime."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import tomllib
from pathlib import Path, PurePosixPath
from typing import Any


QT_NAME_PREFIX = "qt6"
QT_PLUGIN_DIR_NAMES = {
    "plugins",
    "platforms",
    "imageformats",
    "platformthemes",
    "styles",
    "tls",
    "sqldrivers",
    "networkinformation",
}
REPARSE_FLAG = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)

# Qt 6.12 licensing reference lists these Qt modules as GPLv3-only for
# open-source distribution. Detect their conventional shared-library names
# as an early fail-closed guard; this is a denylist, not a replacement for
# complete binary-to-module/license review.
GPL_ONLY_QT_DLL_PREFIXES = (
    "qt6canvaspainter",
    "qt6coap",
    "qt6graphs",
    "qt6grpc",
    "qt6httpserver",
    "qt6lottieanimation",
    "qt6mqtt",
    "qt6networkauthorization",
    "qt6qmlcompiler",
    "qt6quick3d",
    "qt6quicktimeline",
    "qt6virtualkeyboard",
    "qt6waylandcompositor",
)


def _sha256(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            total += len(chunk)
            digest.update(chunk)
    return total, digest.hexdigest()


def _classify(relative: PurePosixPath) -> str | None:
    name = relative.name.casefold()
    parts = tuple(part.casefold() for part in relative.parts)
    if name.startswith(QT_NAME_PREFIX) and relative.suffix.casefold() in {".dll", ".pyd"}:
        return "qt_shared_library"
    if relative.suffix.casefold() == ".pyd" and "pyside6" in parts:
        return "pyside_extension"
    if relative.suffix.casefold() == ".pyd" and "shiboken6" in parts:
        return "shiboken_extension"
    if relative.suffix.casefold() == ".dll" and any(
        part in QT_PLUGIN_DIR_NAMES for part in parts[:-1]
    ):
        return "qt_plugin_candidate"
    return None


def collect_inventory(runtime_root: Path) -> dict[str, Any]:
    runtime_root = Path(runtime_root)
    try:
        root_info = runtime_root.lstat()
    except OSError as exc:
        raise RuntimeError(f"Frozen runtime root is unavailable: {runtime_root}") from exc
    if (
        not stat.S_ISDIR(root_info.st_mode)
        or stat.S_ISLNK(root_info.st_mode)
        or getattr(root_info, "st_file_attributes", 0) & REPARSE_FLAG
    ):
        raise RuntimeError("Frozen runtime root must be a real directory")

    records: list[dict[str, Any]] = []
    detected_gpl_only_modules: list[str] = []
    for path in runtime_root.rglob("*"):
        folded_name = path.name.casefold()
        if (
            path.suffix.casefold() in {".dll", ".pyd"}
            and any(folded_name.startswith(prefix) for prefix in GPL_ONLY_QT_DLL_PREFIXES)
        ):
            detected_gpl_only_modules.append(
                path.relative_to(runtime_root).as_posix()
            )
        relative = PurePosixPath(path.relative_to(runtime_root).as_posix())
        category = _classify(relative)
        if category is None:
            continue
        try:
            info = path.lstat()
        except OSError as exc:
            raise RuntimeError(f"Qt runtime candidate cannot be inspected: {relative}") from exc
        if (
            not stat.S_ISREG(info.st_mode)
            or stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & REPARSE_FLAG
            or info.st_size <= 0
        ):
            raise RuntimeError(f"Qt runtime candidate is not a regular non-empty file: {relative}")
        size, digest = _sha256(path)
        records.append(
            {
                "path": relative.as_posix(),
                "category": category,
                "size_bytes": size,
                "sha256": digest,
                "license_mapping": "requires_release_specific_review",
            }
        )

    if not records:
        raise RuntimeError(
            "No Qt, PySide or Shiboken runtime binaries were discovered in the frozen application"
        )

    return {
        "schema_version": 1,
        "product": "Infinity Universal Converter",
        "application_license": "Proprietary",
        "selected_qt_license_option": "LGPL-3.0-only",
        "runtime_directory": str(runtime_root),
        "file_count": len(records),
        "categories": {
            category: sum(record["category"] == category for record in records)
            for category in sorted({record["category"] for record in records})
        },
        "files": sorted(records, key=lambda record: record["path"].casefold()),
        "detected_gpl_only_modules": sorted(
            detected_gpl_only_modules, key=str.casefold
        ),
        "license_mapping_verified": False,
        "gpl_only_module_presence": (
            "detected" if detected_gpl_only_modules
            else "not_detected_by_known_qt_6_12_gpl_dll_denylist"
        ),
        "redistribution_cleared": False,
        "legal_review_required": True,
    }


def write_inventory(runtime_root: Path, output_path: Path) -> dict[str, Any]:
    inventory = collect_inventory(runtime_root)
    output_path = Path(output_path)
    if output_path.is_symlink():
        raise RuntimeError("Qt runtime inventory output must not be a symlink")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(inventory, ensure_ascii=False, indent=2) + "\n"
    output_path.write_text(payload, encoding="utf-8", newline="\n")

    project_path = Path(__file__).resolve().parents[1] / "pyproject.toml"
    if project_path.is_file():
        with project_path.open("rb") as stream:
            project_version = str(tomllib.load(stream)["project"]["version"])
        inventory["application_version"] = project_version
        output_path.write_text(
            json.dumps(inventory, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    audit_path = output_path.parent / "third_party_licenses" / "license-audit.json"
    if audit_path.is_file() and not audit_path.is_symlink():
        try:
            audit = json.loads(audit_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("Generated licensing audit is invalid") from exc
        audit["qt_runtime_inventory_file"] = output_path.name
        audit["qt_runtime_file_count"] = inventory["file_count"]
        audit["qt_license_mapping_verified"] = False
        audit["gpl_only_module_presence"] = inventory["gpl_only_module_presence"]
        audit["detected_gpl_only_modules"] = inventory["detected_gpl_only_modules"]
        audit["redistribution_cleared"] = False
        audit["legal_review_required"] = True
        audit_path.write_text(
            json.dumps(audit, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    return inventory


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    inventory = write_inventory(args.runtime_root, args.output)
    print(
        "Inventoried "
        f"{inventory['file_count']} Qt/PySide/Shiboken runtime files. "
        "Component license mapping and legal clearance remain pending."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
