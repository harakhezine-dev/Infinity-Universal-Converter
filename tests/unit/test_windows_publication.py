"""Windows-only tests for handle-relative output publication."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.security.windows_publication import (
    get_windows_file_identity,
    publish_no_replace,
)


pytestmark = pytest.mark.skipif(
    os.name != "nt",
    reason="The native handle-relative publisher requires Windows",
)


def _publish(source: Path, destination: Path) -> None:
    publish_no_replace(
        source,
        destination,
        expected_parent_identity=get_windows_file_identity(
            destination.parent,
            expect_directory=True,
        ),
        expected_stage_identity=get_windows_file_identity(
            source,
            expect_directory=False,
        ),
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


def test_ntdll_rename_uses_relative_name_and_pinned_parent(tmp_path):
    """The native rename API must publish relative to the opened directory."""
    from app.security import windows_publication as publication

    staged_file = tmp_path / "staged.bin"
    destination = tmp_path / "relative-target.bin"
    staged_file.write_bytes(b"control-output")

    kernel32 = publication._load_kernel32()
    parent_handle = publication._open_handle(
        kernel32,
        tmp_path,
        access=(
            publication._FILE_ADD_FILE
            | publication._FILE_TRAVERSE
            | publication._FILE_READ_ATTRIBUTES
        ),
        flags=publication._FILE_FLAG_BACKUP_SEMANTICS,
        share=publication._FILE_SHARE_READ | publication._FILE_SHARE_WRITE,
    )
    stage_handle = publication._open_handle(
        kernel32,
        staged_file,
        access=(
            publication._GENERIC_READ
            | publication._DELETE
            | publication._FILE_READ_ATTRIBUTES
        ),
        flags=publication._FILE_FLAG_OPEN_REPARSE_POINT,
        share=publication._FILE_SHARE_READ,
    )
    try:
        publication._rename_relative(
            kernel32,
            stage_handle,
            parent_handle,
            destination.name,
            destination,
        )
    finally:
        kernel32.CloseHandle(stage_handle)
        kernel32.CloseHandle(parent_handle)

    assert destination.read_bytes() == b"control-output"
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
    parent_identity = get_windows_file_identity(
        output,
        expect_directory=True,
    )
    stage_identity = get_windows_file_identity(
        staged_file,
        expect_directory=False,
    )

    with pytest.raises(OSError, match="identity changed"):
        publish_no_replace(
            staged_file,
            destination,
            expected_parent_identity=(
                parent_identity[0] + 1,
                parent_identity[1],
            ),
            expected_stage_identity=stage_identity,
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

    parent_identity = get_windows_file_identity(
        output,
        expect_directory=True,
    )
    stage_identity = get_windows_file_identity(
        staged_file,
        expect_directory=False,
    )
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
            expected_parent_identity=parent_identity,
            expected_stage_identity=stage_identity,
        )

    assert not destination.exists()
    assert not (moved_output / "document.bin").exists()
    assert not staged_file.exists()
