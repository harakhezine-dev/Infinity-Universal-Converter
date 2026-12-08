"""Build a checksum-pinned Qt LGPLv3 corresponding-source archive."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import urllib.request
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from collections.abc import Callable


@dataclass(frozen=True)
class SourceArtifact:
    component: str
    version: str
    filename: str
    url: str
    size_bytes: int
    sha256: str


ARTIFACTS = (
    SourceArtifact(
        component="Qt framework",
        version="6.12.1",
        filename="qt-everywhere-src-6.12.1.tar.xz",
        url=(
            "https://download.qt.io/official_releases/qt/6.12/6.12.1/"
            "single/qt-everywhere-src-6.12.1.tar.xz"
        ),
        size_bytes=444_372_928,
        sha256="cedb7a6dd4aec5d1c9d03df46028a523c9a274869528a6f3041667f47d14966f",
    ),
    SourceArtifact(
        component="Qt for Python / PySide / Shiboken",
        version="6.12.1",
        filename="pyside-setup-everywhere-src-6.12.1.tar.xz",
        url=(
            "https://download.qt.io/official_releases/QtForPython/pyside6/"
            "PySide6-6.12.1-src/pyside-setup-everywhere-src-6.12.1.tar.xz"
        ),
        size_bytes=18_260_624,
        sha256="0aa1cc6fccad1a3d326c01a793597d2c7cc9c81a9da2c2dd37e5d0bab04f2300",
    ),
)

SOURCE_BUNDLE_NAME = "IUC-Qt-LGPLv3-Corresponding-Sources-6.12.1.zip"
MAX_DOWNLOAD_BYTES = 500 * 1024 * 1024
CHUNK_BYTES = 1024 * 1024


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def download_verified(
    artifact: SourceArtifact,
    destination: Path,
    *,
    opener: Callable | None = None,
) -> None:
    """Stream an official source archive and reject size or digest mismatch."""
    if not 0 < artifact.size_bytes <= MAX_DOWNLOAD_BYTES:
        raise ValueError(f"Unsafe source archive size: {artifact.filename}")
    if len(artifact.sha256) != 64 or any(
        char not in "0123456789abcdef" for char in artifact.sha256
    ):
        raise ValueError(f"Invalid pinned SHA-256: {artifact.filename}")
    if not artifact.url.startswith("https://download.qt.io/"):
        raise ValueError(f"Source URL is outside the official Qt download host: {artifact.filename}")

    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".part")
    if temporary.exists() or temporary.is_symlink():
        raise FileExistsError(f"Refusing to reuse a temporary source file: {temporary}")

    request = urllib.request.Request(
        artifact.url,
        headers={"User-Agent": "Infinity-Universal-Converter-LGPL-source-builder/1.0"},
    )
    open_url = opener or urllib.request.urlopen
    digest = hashlib.sha256()
    total = 0

    try:
        with open_url(request, timeout=180) as response:
            with temporary.open("xb") as output:
                while True:
                    chunk = response.read(CHUNK_BYTES)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > artifact.size_bytes:
                        raise ValueError(
                            f"Source archive exceeds pinned size: {artifact.filename}"
                        )
                    digest.update(chunk)
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())

        if total != artifact.size_bytes:
            raise ValueError(
                f"Source archive size mismatch for {artifact.filename}: "
                f"expected {artifact.size_bytes}, received {total}"
            )
        if digest.hexdigest() != artifact.sha256:
            raise ValueError(f"Source archive SHA-256 mismatch: {artifact.filename}")
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(f"Refusing to replace an existing source archive: {destination}")
        os.replace(temporary, destination)
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def create_source_bundle(
    output_directory: Path,
    *,
    artifacts: tuple[SourceArtifact, ...] = ARTIFACTS,
    opener: Callable | None = None,
) -> Path:
    """Create a ZIP containing official source archives and a verified manifest."""
    output_directory = Path(output_directory)
    if output_directory.is_symlink():
        raise RuntimeError("Source output directory must not be a symlink")
    output_directory.mkdir(parents=True, exist_ok=True)

    downloaded: list[Path] = []
    for artifact in artifacts:
        destination = output_directory / artifact.filename
        if destination.exists():
            if destination.is_symlink() or not destination.is_file():
                raise RuntimeError(f"Unsafe existing source archive: {destination}")
            if (
                destination.stat().st_size != artifact.size_bytes
                or sha256_file(destination) != artifact.sha256
            ):
                raise ValueError(f"Existing source archive failed verification: {artifact.filename}")
        else:
            download_verified(artifact, destination, opener=opener)
        downloaded.append(destination)

    manifest = {
        "schema_version": 1,
        "product": "Infinity Universal Converter",
        "license_option": "LGPL-3.0-only",
        "source_bundle": SOURCE_BUNDLE_NAME,
        "artifacts": [asdict(artifact) for artifact in artifacts],
        "note": (
            "Official unmodified source archives for the matching Qt, PySide "
            "and Shiboken binary versions. Upstream license terms remain applicable."
        ),
    }
    manifest_path = output_directory / "SOURCE-MANIFEST.json"
    readme_path = output_directory / "README.txt"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    readme_path.write_text(
        "Infinity Universal Converter — Qt LGPLv3 corresponding sources\n"
        "Qt 6.12.1 and Qt for Python / PySide / Shiboken 6.12.1\n\n"
        "These official source archives correspond to the Qt shared libraries "
        "and PySide/Shiboken runtime intended for the matching IUC build.\n"
        "Verify the archives using SOURCE-MANIFEST.json. The archives are "
        "provided without an additional source fee. Upstream license and "
        "copyright notices remain applicable.\n\n"
        "This bundle covers Qt/PySide/Shiboken components only. The proprietary "
        "IUC application source is governed by the repository root LICENSE.\n",
        encoding="utf-8",
        newline="\n",
    )

    bundle_path = output_directory / SOURCE_BUNDLE_NAME
    temporary_bundle = bundle_path.with_name(bundle_path.name + ".part")
    if bundle_path.exists() or bundle_path.is_symlink() or temporary_bundle.exists():
        raise FileExistsError(f"Refusing to overwrite source bundle: {bundle_path}")

    try:
        with zipfile.ZipFile(
            temporary_bundle,
            mode="w",
            compression=zipfile.ZIP_STORED,
            allowZip64=True,
        ) as archive:
            archive.write(readme_path, "README.txt")
            archive.write(manifest_path, "SOURCE-MANIFEST.json")
            for artifact, source_path in zip(artifacts, downloaded, strict=True):
                archive.write(source_path, artifact.filename)

        with zipfile.ZipFile(temporary_bundle, mode="r") as archive:
            bad_entry = archive.testzip()
            if bad_entry is not None:
                raise RuntimeError(f"Source ZIP CRC validation failed: {bad_entry}")
            expected = {
                "README.txt",
                "SOURCE-MANIFEST.json",
                *(artifact.filename for artifact in artifacts),
            }
            if set(archive.namelist()) != expected:
                raise RuntimeError("Source ZIP entries do not match its source manifest")

        os.replace(temporary_bundle, bundle_path)
    except Exception:
        temporary_bundle.unlink(missing_ok=True)
        raise

    return bundle_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    bundle = create_source_bundle(args.output_dir)
    print(f"Created Qt LGPLv3 source bundle: {bundle}")
    print(f"Size: {bundle.stat().st_size} bytes")
    print(f"SHA-256: {sha256_file(bundle)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
