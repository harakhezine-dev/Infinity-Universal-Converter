"""Create a traceable manifest for the signed Windows release candidate."""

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
) -> dict[str, object]:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("version must be semantic MAJOR.MINOR.PATCH")
    if not re.fullmatch(r"[0-9a-f]{40}", source_commit):
        raise ValueError("source_commit must be a full 40-character Git SHA")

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

    signing_status = "unsigned-validation-build"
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

    manifest = {
        "schema_version": 1,
        "product": "Infinity Universal Converter",
        "version": version,
        "architecture": "windows-x64",
        "source_commit": source_commit,
        "signing_status": signing_status,
        "assets": asset_records,
        "qt_lgpl_source_bundle_required": True,
        "qt_lgpl_source_bundle_included": True,
        "license_mapping_verified": False,
        "redistribution_cleared": False,
        "legal_review_required": True,
        "release_state": "validation-only" if signing_status != "signed-and-verified" else "draft-candidate-pending-legal-release-approval",
        "limitations": [
            "A successful build or signature does not establish legal redistribution clearance.",
            "Native license mapping remains subject to exact component-level review.",
            "The LGPL replacement/relinking test and independent legal approval remain separate release gates.",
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
    args = parser.parse_args()
    result = create_release_manifest(
        args.dist_dir,
        version=args.version,
        source_commit=args.source_commit,
        signing_attestation=args.signing_attestation,
    )
    print(
        f"Created release manifest for {len(result['assets'])} assets "
        f"at commit {result['source_commit']}."
    )
    print(f"Signing status: {result['signing_status']}")
    print("Redistribution cleared: false")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
