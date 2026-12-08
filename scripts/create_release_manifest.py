"""Create a traceable manifest for a signed or explicitly unsigned Windows candidate."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path


REQUIRED_ASSETS = (
    "IUC-Setup-{version}.exe",
    "IUC-Portable-{version}.zip",
    "IUC-Source-{version}.zip",
    "IUC-Qt-LGPLv3-Corresponding-Sources-6.12.1.zip",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def create_release_manifest(
    dist_directory: Path,
    *,
    version: str,
    source_commit: str,
    signing_attestation: Path | None = None,
    defender_report: Path | None = None,
    native_dependency_report: Path | None = None,
    native_dependency_review_approved: bool = False,
    native_dependency_review_record_url: str | None = None,
    legal_review_approved: bool = False,
    legal_review_record_url: str | None = None,
    native_license_mapping_verified: bool = False,
    native_license_mapping_record_url: str | None = None,
    qt_relink_test_approved: bool = False,
    qt_relink_test_record_url: str | None = None,
) -> dict[str, object]:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("version must be semantic MAJOR.MINOR.PATCH")
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", source_commit):
        raise ValueError("source_commit must be a full 40- or 64-character Git object ID")

    dist = Path(dist_directory)
    if dist.is_symlink() or not dist.is_dir():
        raise RuntimeError("Release asset directory must be a real directory")

    asset_records: list[dict[str, object]] = []
    for pattern in REQUIRED_ASSETS:
        path = dist / pattern.format(version=version)
        if path.is_symlink() or not path.is_file() or path.stat().st_size <= 0:
            raise RuntimeError(f"Required release asset is missing or unsafe: {path.name}")
        asset_records.append(
            {
                "filename": path.name,
                "size_bytes": path.stat().st_size,
                "sha256": _sha256(path),
            }
        )

    sums_path = dist / "SHA256SUMS.txt"
    if sums_path.is_symlink() or not sums_path.is_file():
        raise RuntimeError("SHA256SUMS.txt is required before creating a release manifest")
    sum_lines = sums_path.read_text(encoding="ascii").splitlines()
    sums = {}
    for line in sum_lines:
        match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9._-]+)", line)
        if not match:
            raise RuntimeError("SHA256SUMS.txt contains a malformed record")
        digest, filename = match.groups()
        if filename in sums:
            raise RuntimeError(f"SHA256SUMS.txt contains a duplicate filename: {filename}")
        sums[filename] = digest

    for asset in asset_records:
        filename = str(asset["filename"])
        if sums.get(filename) != asset["sha256"]:
            raise RuntimeError(f"SHA256SUMS.txt does not match release asset: {filename}")

    signing_status = "unsigned"
    if signing_attestation is not None:
        attestation_path = Path(signing_attestation)
        if attestation_path.is_symlink() or not attestation_path.is_file():
            raise RuntimeError("Signing attestation was requested but is missing")
        try:
            attestation = json.loads(attestation_path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("Signing attestation is invalid") from exc
        if attestation.get("signing_status") != "signed-and-verified":
            raise RuntimeError("Signing attestation does not confirm verified Authenticode signatures")
        signing_status = "signed-and-verified"

    defender_status = "not-performed"
    if defender_report is not None:
        scan_path = Path(defender_report)
        if scan_path.is_symlink() or not scan_path.is_file():
            raise RuntimeError("Microsoft Defender scan report is missing or unsafe")
        try:
            scan = json.loads(scan_path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("Microsoft Defender scan report is invalid") from exc
        defender_status = str(scan.get("scan_status", "invalid"))

    native_dependency_status = "not-reviewed"
    unresolved_dependency_count = None
    if native_dependency_report is not None:
        dependency_path = Path(native_dependency_report)
        if dependency_path.is_symlink() or not dependency_path.is_file():
            raise RuntimeError("Native dependency report is missing or unsafe")
        try:
            dependency_report = json.loads(dependency_path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("Native dependency report is invalid") from exc
        unresolved_dependency_count = dependency_report.get("unresolved_dependency_count")
        if not isinstance(unresolved_dependency_count, int) or unresolved_dependency_count < 0:
            raise RuntimeError("Native dependency report has no valid unresolved-dependency count")
        native_dependency_status = (
            "no-unresolved-imports-detected"
            if unresolved_dependency_count == 0
            else "manual-review-approved"
            if native_dependency_review_approved
               and native_dependency_review_record_url
               and native_dependency_review_record_url.startswith("https://")
            else "manual-review-required"
        )

    approvals = (
        ("legal review", legal_review_approved, legal_review_record_url),
        ("native license mapping", native_license_mapping_verified, native_license_mapping_record_url),
        ("Qt replacement/relinking test", qt_relink_test_approved, qt_relink_test_record_url),
        ("native dependency review", native_dependency_review_approved, native_dependency_review_record_url),
    )
    for label, approved, record_url in approvals:
        if approved and (not record_url or not record_url.startswith("https://")):
            raise ValueError(f"An HTTPS evidence record URL is required when {label} is marked approved")

    legal_clearance = all(item[1] for item in approvals)
    technical_release_clearance = (
        defender_status == "completed-no-new-detections"
        and native_dependency_status in {
            "no-unresolved-imports-detected",
            "manual-review-approved",
        }
    )
    redistribution_cleared = legal_clearance and technical_release_clearance

    manifest = {
        "schema_version": 1,
        "product": "Infinity Universal Converter",
        "version": version,
        "architecture": "windows-x64",
        "source_commit": source_commit,
        "signing_status": signing_status,
        "signing_required": False,
        "signing_policy": "optional",
        "unsigned_windows_warning": (
            "This build is unsigned. Windows may display an Unknown Publisher or "
            "SmartScreen reputation warning. Verify SHA-256 checksums and obtain "
            "the installer only from the official release page."
            if signing_status == "unsigned"
            else None
        ),
        "assets": asset_records,
        "qt_lgpl_source_bundle_required": True,
        "qt_lgpl_source_bundle_included": True,
        "defender_scan_status": defender_status,
        "native_dependency_review_status": native_dependency_status,
        "unresolved_native_dependency_count": unresolved_dependency_count,
        "native_dependency_review_approved": native_dependency_review_approved,
        "native_dependency_review_record_url": native_dependency_review_record_url,
        "legal_review_approved": legal_review_approved,
        "legal_review_record_url": legal_review_record_url,
        "license_mapping_verified": native_license_mapping_verified,
        "native_license_mapping_record_url": native_license_mapping_record_url,
        "qt_relink_test_approved": qt_relink_test_approved,
        "qt_relink_test_record_url": qt_relink_test_record_url,
        "redistribution_cleared": redistribution_cleared,
        "legal_review_required": not legal_clearance,
        "release_state": (
            "draft-candidate-pending-owner-publication"
            if redistribution_cleared
            else "validation-only-or-release-blocked"
        ),
        "limitations": [
            "Code signing is optional and its status is disclosed; a signature does not establish legal redistribution clearance.",
            "Legal and technical approval flags are external evidence assertions and require review record URLs.",
            "Native imports, all third-party components and the Qt replacement/relinking test must be reviewed before clearance.",
        ],
    }
    target = dist / "IUC-Release-Manifest.json"
    if target.exists() or target.is_symlink():
        raise RuntimeError("Refusing to overwrite an existing IUC release manifest")
    target.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist-dir", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--signing-attestation", type=Path)
    parser.add_argument("--defender-report", type=Path)
    parser.add_argument("--native-dependency-report", type=Path)
    parser.add_argument("--native-dependency-review-approved", action="store_true")
    parser.add_argument("--native-dependency-review-record-url")
    parser.add_argument("--legal-review-approved", action="store_true")
    parser.add_argument("--legal-review-record-url")
    parser.add_argument("--native-license-mapping-verified", action="store_true")
    parser.add_argument("--native-license-mapping-record-url")
    parser.add_argument("--qt-relink-test-approved", action="store_true")
    parser.add_argument("--qt-relink-test-record-url")
    args = parser.parse_args()
    result = create_release_manifest(
        args.dist_dir,
        version=args.version,
        source_commit=args.source_commit,
        signing_attestation=args.signing_attestation,
        defender_report=args.defender_report,
        native_dependency_report=args.native_dependency_report,
        native_dependency_review_approved=args.native_dependency_review_approved,
        native_dependency_review_record_url=args.native_dependency_review_record_url,
        legal_review_approved=args.legal_review_approved,
        legal_review_record_url=args.legal_review_record_url,
        native_license_mapping_verified=args.native_license_mapping_verified,
        native_license_mapping_record_url=args.native_license_mapping_record_url,
        qt_relink_test_approved=args.qt_relink_test_approved,
        qt_relink_test_record_url=args.qt_relink_test_record_url,
    )
    print(
        f"Created release manifest for {len(result['assets'])} assets "
        f"at commit {result['source_commit']}."
    )
    print(f"Signing status: {result['signing_status']}")
    print(f"Redistribution cleared: {result['redistribution_cleared']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
