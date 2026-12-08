"""Tests for the pinned Qt LGPL corresponding-source bundle builder."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from scripts.prepare_qt_lgpl_source_bundle import (
    SOURCE_BUNDLE_NAME,
    SourceArtifact,
    create_source_bundle,
    download_verified,
)


class FakeResponse:
    def __init__(self, payload: bytes):
        self._stream = io.BytesIO(payload)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self._stream.close()

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)


def _artifact(payload: bytes, name: str = "fake-source.tar.xz") -> SourceArtifact:
    return SourceArtifact(
        component="Test source",
        version="1.0",
        filename=name,
        url="https://download.qt.io/test/" + name,
        size_bytes=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
    )


def test_download_verified_checks_size_digest_and_keeps_exact_bytes(tmp_path):
    payload = b"small official source fixture"
    artifact = _artifact(payload)
    destination = tmp_path / artifact.filename

    download_verified(
        artifact,
        destination,
        opener=lambda _request, timeout: FakeResponse(payload),
    )

    assert destination.read_bytes() == payload
    assert not destination.with_name(destination.name + ".part").exists()


def test_download_verified_rejects_digest_mismatch_and_removes_partial_file(tmp_path):
    payload = b"source content"
    artifact = _artifact(payload)
    destination = tmp_path / artifact.filename
    wrong = SourceArtifact(
        component=artifact.component,
        version=artifact.version,
        filename=artifact.filename,
        url=artifact.url,
        size_bytes=artifact.size_bytes,
        sha256="0" * 64,
    )

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        download_verified(
            wrong,
            destination,
            opener=lambda _request, timeout: FakeResponse(payload),
        )

    assert not destination.exists()
    assert not destination.with_name(destination.name + ".part").exists()


def test_source_bundle_contains_sources_readme_and_manifest(tmp_path):
    first_payload = b"qt source"
    second_payload = b"pyside source"
    artifacts = (
        _artifact(first_payload, "qt.tar.xz"),
        _artifact(second_payload, "pyside.tar.xz"),
    )

    def opener(request, timeout):
        url = request.full_url
        payload = first_payload if url.endswith("qt.tar.xz") else second_payload
        return FakeResponse(payload)

    bundle = create_source_bundle(tmp_path / "sources", artifacts=artifacts, opener=opener)

    assert bundle.name == SOURCE_BUNDLE_NAME
    with zipfile.ZipFile(bundle) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == {
            "README.txt",
            "SOURCE-MANIFEST.json",
            "qt.tar.xz",
            "pyside.tar.xz",
        }
        manifest = json.loads(archive.read("SOURCE-MANIFEST.json"))
        assert manifest["license_option"] == "LGPL-3.0-only"
        assert [item["filename"] for item in manifest["artifacts"]] == [
            "qt.tar.xz",
            "pyside.tar.xz",
        ]
        assert archive.read("qt.tar.xz") == first_payload
        assert archive.read("pyside.tar.xz") == second_payload


def test_existing_bad_source_archive_is_not_silently_replaced(tmp_path):
    payload = b"good source"
    artifact = _artifact(payload)
    output = tmp_path / "sources"
    output.mkdir()
    (output / artifact.filename).write_bytes(b"bad source")

    with pytest.raises(ValueError, match="failed verification"):
        create_source_bundle(output, artifacts=(artifact,))


def test_non_official_source_host_is_rejected(tmp_path):
    artifact = SourceArtifact(
        component="Test source",
        version="1.0",
        filename="fake.tar.xz",
        url="https://example.invalid/fake.tar.xz",
        size_bytes=1,
        sha256=hashlib.sha256(b"x").hexdigest(),
    )

    with pytest.raises(ValueError, match="official Qt download host"):
        download_verified(artifact, tmp_path / artifact.filename)
