"""Create a build-specific, hash-pinned Python dependency lock and CycloneDX SBOM."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit


def _normalized_name(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).lower()


def _safe_source_url(value: str) -> str:
    """Remove query strings and credentials from package artifact URLs."""
    parsed = urlsplit(value)
    if not parsed.scheme or not parsed.hostname:
        return "redacted-non-http-source"
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{parsed.hostname}{port}{parsed.path}"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def build_provenance(
    report_path: Path,
    lock_path: Path,
    sbom_path: Path,
    provenance_path: Path,
    *,
    source_commit: str,
) -> dict[str, object]:
    report_path = Path(report_path)
    if report_path.is_symlink() or not report_path.is_file():
        raise RuntimeError(f"pip install report is missing or unsafe: {report_path}")
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", source_commit):
        raise ValueError("source_commit must be a full 40- or 64-character Git object ID")

    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("pip install report is invalid JSON") from exc
    installs = report.get("install")
    if not isinstance(installs, list) or not installs:
        raise RuntimeError("pip install report does not contain installed distributions")

    components: list[dict[str, object]] = []
    requirements: list[str] = []
    local_projects: list[dict[str, str]] = []
    seen: set[str] = set()

    for item in installs:
        if not isinstance(item, dict):
            raise RuntimeError("pip install report contains an invalid entry")
        metadata = item.get("metadata") or {}
        name = metadata.get("name")
        version = metadata.get("version")
        download = item.get("download_info") or {}
        url = str(download.get("url", ""))

        if not isinstance(name, str) or not name.strip():
            raise RuntimeError("pip install report contains a distribution without a name")
        if not isinstance(version, str) or not version.strip():
            raise RuntimeError(f"pip install report contains an invalid version for {name}")

        archive_info = download.get("archive_info") or {}
        hashes = archive_info.get("hashes") or {}
        digest = hashes.get("sha256")
        if not digest:
            legacy_hash = str(archive_info.get("hash", ""))
            if legacy_hash.startswith("sha256="):
                digest = legacy_hash.split("=", 1)[1]

        normalized = _normalized_name(name)
        if not digest:
            # Editable local project installs are tied to this source commit,
            # not to a wheel download. Any other un-hashed artifact fails closed.
            if url.startswith("file:") or item.get("is_direct") is True:
                local_projects.append(
                    {"name": name, "version": version, "source_commit": source_commit}
                )
                continue
            raise RuntimeError(
                f"No SHA-256 wheel/archive hash was recorded for external package {name}=={version}"
            )
        if not re.fullmatch(r"[0-9a-fA-F]{64}", str(digest)):
            raise RuntimeError(f"Invalid SHA-256 for {name}=={version}")

        key = f"{normalized}=={version}"
        if key in seen:
            raise RuntimeError(f"Duplicate package in pip install report: {key}")
        seen.add(key)
        digest = str(digest).lower()
        requirements.append(f"{key} --hash=sha256:{digest}")

        components.append(
            {
                "type": "library",
                "name": name,
                "version": version,
                "purl": f"pkg:pypi/{normalized}@{version}",
                "hashes": [{"alg": "SHA-256", "content": digest}],
                "properties": [
                    {"name": "iuc:sourceCommit", "value": source_commit},
                    {"name": "iuc:artifactUrl", "value": _safe_source_url(url)},
                    {"name": "iuc:hashProvenance", "value": "pip-install-report"},
                ],
            }
        )

    if not components:
        raise RuntimeError("No external Python wheel artifacts were found in the install report")

    requirements.sort(key=str.casefold)
    lock_path = Path(lock_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(
        "# Generated from the exact pip install report for this Windows build.\n"
        "# These hashes identify downloaded wheel/archive bytes, not source repositories.\n"
        + "\n".join(requirements)
        + "\n",
        encoding="utf-8",
        newline="\n",
    )

    bom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {
            "component": {
                "type": "application",
                "name": "Infinity Universal Converter Windows build environment",
                "version": "3.0.0",
                "properties": [
                    {"name": "iuc:sourceCommit", "value": source_commit},
                    {"name": "iuc:provenanceType", "value": "pip-install-report"},
                ],
            }
        },
        "components": sorted(components, key=lambda value: str(value["name"]).casefold()),
    }
    sbom_path = Path(sbom_path)
    sbom_path.parent.mkdir(parents=True, exist_ok=True)
    sbom_path.write_text(
        json.dumps(bom, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    provenance = {
        "schema_version": 1,
        "product": "Infinity Universal Converter",
        "application_version": "3.0.0",
        "source_commit": source_commit,
        "pip_report_sha256": _sha256_file(report_path),
        "hashed_external_distributions": len(components),
        "local_source_distributions": local_projects,
        "requirements_lock": lock_path.name,
        "cyclonedx_sbom": sbom_path.name,
        "all_external_distributions_hashed": True,
        "reproducibility_note": (
            "This is a build-specific resolved-artifact lock created from the "
            "actual pip install report. It is evidence for this build and does "
            "not replace pinned source inputs or a reviewed committed lockfile."
        ),
    }
    provenance_path = Path(provenance_path)
    provenance_path.parent.mkdir(parents=True, exist_ok=True)
    provenance_path.write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return provenance


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--sbom", type=Path, required=True)
    parser.add_argument("--provenance", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    args = parser.parse_args()
    result = build_provenance(
        args.report,
        args.lock,
        args.sbom,
        args.provenance,
        source_commit=args.source_commit,
    )
    print(
        f"Recorded {result['hashed_external_distributions']} external Python "
        "packages with SHA-256 artifact hashes."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
