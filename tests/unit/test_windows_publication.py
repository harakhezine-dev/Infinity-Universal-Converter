"""Windows-only tests for handle-relative output publication."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.security.windows_publication import publish_no_replace


pytestmark = pytest.mark.skipif(
    os.name != "nt",
    reason="The native handle-relative publisher requires Windows",
)


def _publish(source: Path, destination: Path) -> None:
    parent_info = destination.parent.stat()
    stage_info = source.lstat()
    publish_no_replace(
        source,
        destination,
        expected_parent_device=parent_info.st_dev,
        expected_parent_inode=parent_info.st_ino,
        expected_stage_device=stage_info.st_dev,
        expected_stage_inode=stage_info.st_ino,
    )


def test_publishes_file_relative_to_pinned_parent_handle(tmp_path):
    staging = tmp_path / "staging"
    output = tmp_path / "output"
    staging.mkdir()
    output.mkdir()
    staged_file = staging / "document.bin"
    destination = output / "document.bin"
    staged_file.write_bytes(b"verified-output")

    _publish(staged_file, destination)

    assert destination.read_bytes() == b"verified-output"
    assert not staged_file.exists()


def test_never_replaces_a_destination_that_already_exists(tmp_path):
    staging = tmp_path / "staging"
    output = tmp_path / "output"
    staging.mkdir()
    output.mkdir()
    staged_file = staging / "document.bin"
    destination = output / "document.bin"
    staged_file.write_bytes(b"new-content")
    destination.write_bytes(b"keep-existing")

    with pytest.raises(FileExistsError):
        _publish(staged_file, destination)

    assert destination.read_bytes() == b"keep-existing"
    assert staged_file.read_bytes() == b"new-content"


def test_rejects_a_parent_identity_mismatch(tmp_path):
    staging = tmp_path / "staging"
    output = tmp_path / "output"
    staging.mkdir()
    output.mkdir()
    staged_file = staging / "document.bin"
    destination = output / "document.bin"
    staged_file.write_bytes(b"new-content")
    parent_info = output.stat()
    stage_info = staged_file.stat()

    with pytest.raises(OSError, match="identity changed"):
        publish_no_replace(
            staged_file,
            destination,
            expected_parent_device=parent_info.st_dev + 1,
            expected_parent_inode=parent_info.st_ino,
            expected_stage_device=stage_info.st_dev,
            expected_stage_inode=stage_info.st_ino,
        )

    assert not destination.exists()
    assert staged_file.read_bytes() == b"new-content"


def test_parent_path_replacement_cannot_redirect_or_leave_published_file(
    tmp_path,
    monkeypatch,
):
    from app.security import windows_publication

    staging = tmp_path / "staging"
    output = tmp_path / "output"
    moved_output = tmp_path / "original-output"
    staging.mkdir()
    output.mkdir()
    staged_file = staging / "document.bin"
    destination = output / "document.bin"
    staged_file.write_bytes(b"verified-output")

    parent_info = output.stat()
    stage_info = staged_file.stat()
    original_rename = windows_publication._rename_relative
    raced = {"done": False}

    def replace_parent_after_handle_open(
        kernel32,
        source_handle,
        destination_directory_handle,
        destination_name,
        destination_path,
    ):
        if not raced["done"]:
            raced["done"] = True
            output.rename(moved_output)
            output.mkdir()
        return original_rename(
            kernel32,
            source_handle,
            destination_directory_handle,
            destination_name,
            destination_path,
        )

    monkeypatch.setattr(
        windows_publication,
        "_rename_relative",
        replace_parent_after_handle_open,
    )

    with pytest.raises(OSError, match="output was discarded"):
        publish_no_replace(
            staged_file,
            destination,
            expected_parent_device=parent_info.st_dev,
            expected_parent_inode=parent_info.st_ino,
            expected_stage_device=stage_info.st_dev,
            expected_stage_inode=stage_info.st_ino,
        )

    assert not destination.exists()
    assert not (moved_output / "document.bin").exists()
    assert not staged_file.exists()
