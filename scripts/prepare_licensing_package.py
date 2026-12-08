"""Prepare explicit license notices and audit metadata for Windows packaging."""

from __future__ import annotations

import json
import shutil
import sys
from importlib import metadata
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = ROOT / "build" / "windows"
LICENSE_DIR = BUILD_DIR / "third_party_licenses"
EXPECTED_QT_VERSION = "6.12.1"
DISTRIBUTIONS = {
    "PySide6_Essentials": "PySide6-Essentials",
    "shiboken6": "shiboken6",
}




def _synchronize_third_party_notices(content: str) -> str:
    """Keep the generated Qt license mode consistent with the selected audit."""
    stale = "Qt license mode: UNSELECTED. Redistribution is NOT cleared by this build."
    selected = (
        "Qt license mode: LGPL-3.0-only selected for eligible components. "
        "Redistribution is NOT cleared by this build."
    )
    content = content.replace(stale, selected)
    if "Qt license mode:" not in content:
        content = content.rstrip() + "\\n\\n" + selected + "\\n"
    section_title = "## Selected application and Qt licensing model"
    section = (
        "\\n\\n## Selected application and Qt licensing model\\n\\n"
        "The original Infinity Universal Converter application is proprietary "
        "under the repository root LICENSE. PySide6-Essentials 6.12.1, Shiboken6 "
        "6.12.1 and eligible bundled Qt 6.12.1 libraries are distributed under "
        "the selected LGPL-3.0-only option. The full LGPL text, Qt notice and "
        "corresponding-source offer are included under the Qt directory. "
        "Recipients retain all rights granted by LGPLv3, including library "
        "replacement and relinking. The exact Qt module/binary inventory, "
        "Windows replacement test and independent legal review remain required. "
        "Redistribution is not declared legally cleared by this audit.\\n"
    )
    if section_title not in content:
        content = content.rstrip() + section
    return content
\ndef _copy_regular_source(source: Path, destination: Path) -> None:
    try:
        info = source.lstat()
    except OSError as exc:
        raise RuntimeError(f"Required license source is missing: {source}") from exc
    if source.is_symlink() or not source.is_file() or info.st_size <= 0:
        raise RuntimeError(f"License source is not a regular non-empty file: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def prepare_licensing_package(
    *,
    root: Path = ROOT,
    build_dir: Path = BUILD_DIR,
) -> dict[str, object]:
    root = Path(root)
    build_dir = Path(build_dir)
    license_dir = build_dir / "third_party_licenses"
    audit_path = license_dir / "license-audit.json"
    notices_path = license_dir / "THIRD_PARTY_NOTICES.md"

    if license_dir.is_symlink() or not license_dir.is_dir():
        raise RuntimeError("Windows third-party license directory must exist as a real directory")
    if audit_path.is_symlink() or not audit_path.is_file():
        raise RuntimeError("The generated runtime license audit is missing")
    if notices_path.is_symlink() or not notices_path.is_file():
        raise RuntimeError("The generated third-party notices file is missing")

    app_license_source = root / "LICENSE"
    qt_license_source = root / "licenses" / "Qt" / "LGPL-3.0-only.txt"
    qt_readme_source = root / "licenses" / "Qt" / "README.md"
    source_offer = root / "licenses" / "Qt" / "SOURCE-OFFER.txt"

    app_target = license_dir / "Application" / "PROPRIETARY-LICENSE.txt"
    qt_target = license_dir / "Qt" / "LGPL-3.0-only.txt"
    qt_readme_target = license_dir / "Qt" / "README.md"
    source_offer_target = license_dir / "Qt" / "SOURCE-OFFER.txt"

    _copy_regular_source(app_license_source, app_target)
    _copy_regular_source(qt_license_source, qt_target)
    _copy_regular_source(qt_readme_source, qt_readme_target)
    _copy_regular_source(source_offer, source_offer_target)

    # NSIS displays the proprietary application terms and the complete
    # selected LGPLv3 text before installation. The app still exposes the
    # component-specific notices after installation through Help.
    installer_license = (
        app_target.read_text(encoding="utf-8")
        + "\n\n"
        + "=" * 72
        + "\nQT / PYSIDE6 LGPL-3.0-ONLY LICENSE\n"
        + "=" * 72
        + "\n\n"
        + qt_target.read_text(encoding="utf-8")
        + "\n\n"
        + source_offer_target.read_text(encoding="utf-8")
    )
    installer_license_path = license_dir / "Application" / "INSTALL-LICENSE.txt"
    installer_license_path.write_text(
        installer_license, encoding="utf-8", newline="\n"
    )

    for package_name, display_name in DISTRIBUTIONS.items():
        try:
            distribution = metadata.distribution(package_name)
        except metadata.PackageNotFoundError as exc:
            raise RuntimeError(f"Missing required Qt distribution: {display_name}") from exc
        if distribution.version != EXPECTED_QT_VERSION:
            raise RuntimeError(
                f"Unexpected {display_name} version: {distribution.version}; "
                f"expected {EXPECTED_QT_VERSION}"
            )
        expression = (
            distribution.metadata.get("License-Expression")
            or distribution.metadata.get("License")
            or ""
        )
        if "LGPL-3.0-only" not in expression:
            raise RuntimeError(
                f"{display_name} metadata does not declare the selected LGPL-3.0-only option"
            )

    try:
        from PySide6.QtCore import qVersion
    except Exception as exc:
        raise RuntimeError("PySide6 QtCore could not be imported for version verification") from exc

    qt_version = qVersion()
    if qt_version != EXPECTED_QT_VERSION:
        raise RuntimeError(
            f"Loaded Qt runtime version {qt_version} does not match "
            f"the pinned PySide/Shiboken version {EXPECTED_QT_VERSION}"
        )

    try:
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("The generated license audit is invalid") from exc
    if not isinstance(audit, dict):
        raise RuntimeError("The generated license audit must be a JSON object")

    audit.update(
        {
            "application_license": "Proprietary",
            "application_license_file": "Application/PROPRIETARY-LICENSE.txt",
            "installer_license_file": "Application/INSTALL-LICENSE.txt",
            "qt_license_mode": "LGPL-3.0-only",
            "qt_license_version": EXPECTED_QT_VERSION,
            "qt_runtime_version_verified": qt_version,
            "qt_eligible_distributions": [
                {
                    "name": display_name,
                    "version": EXPECTED_QT_VERSION,
                    "selected_license_option": "LGPL-3.0-only",
                }
                for display_name in DISTRIBUTIONS.values()
            ],
            "qt_lgpl_license_file": "Qt/LGPL-3.0-only.txt",
            "qt_source_offer_file": "Qt/SOURCE-OFFER.txt",
            "qt_source_bundle": "IUC-Qt-LGPLv3-Corresponding-Sources-6.12.1.zip",
            "qt_runtime_inventory_required": True,
            "qt_modified_library_relink_test_required": True,
            "legal_review_required": True,
            "redistribution_cleared": False,
        }
    )
    audit_path.write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    notices_content = notices_path.read_text(encoding="utf-8")
    notices_path.write_text(
        _synchronize_third_party_notices(notices_content),
        encoding="utf-8",
        newline="\n",
    )

    build_info_path = build_dir / "build-info.json"
    if build_info_path.is_file() and not build_info_path.is_symlink():
        try:
            build_info = json.loads(build_info_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("Build info manifest is invalid") from exc
        build_info["application_license"] = "Proprietary"
        build_info["qt_license_mode"] = "LGPL-3.0-only"
        build_info["qt_version"] = qt_version
        build_info["redistribution_cleared"] = False
        build_info["legal_review_required"] = True
        build_info_path.write_text(
            json.dumps(build_info, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    return audit


def main() -> int:
    audit = prepare_licensing_package()
    print("Prepared the proprietary application and Qt LGPLv3 notices.")
    print(f"Qt license mode: {audit['qt_license_mode']}")
    print("Redistribution cleared: false (review and relinking test remain open)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
