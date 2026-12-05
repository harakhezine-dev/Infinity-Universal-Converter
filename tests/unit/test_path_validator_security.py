"""Security regression tests for path validation and input snapshots."""
import os
from pathlib import Path

import pytest

from app.security.errors import (
    FileSizeLimitError,
    InvalidInputFileError,
    InvalidOutputPathError,
)
from app.security.path_validator import PathValidator


def test_snapshot_is_private_copy_and_keeps_original_path(tmp_path):
    source = tmp_path / "source.txt"
    source.write_bytes(b"original-content")
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    result = PathValidator().snapshot_input(source, workspace)

    assert result.path != source
    assert result.path.parent == workspace
    assert result.path.read_bytes() == b"original-content"
    assert result.source_path == source.resolve()
    assert result.original_path == source.resolve()
    assert result.size_bytes == len(b"original-content")
    if os.name != "nt":
        assert result.path.stat().st_mode & 0o077 == 0


def test_snapshot_enforces_size_limit_and_cleans_partial_file(tmp_path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"123456")
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    with pytest.raises(FileSizeLimitError):
        PathValidator(max_input_bytes=5).snapshot_input(source, workspace)

    assert list(workspace.iterdir()) == []


def test_input_symlink_is_rejected(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("source", encoding="utf-8")
    link = tmp_path / "link.txt"

    try:
        link.symlink_to(source)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks are not available in this environment")

    with pytest.raises(InvalidInputFileError):
        PathValidator().validate_input(link)


def test_output_identity_is_captured_for_existing_file(tmp_path):
    output = tmp_path / "output.bin"
    output.write_bytes(b"old")

    result = PathValidator().validate_output(output, overwrite=True)

    assert result.exists
    assert result.target_size == 3
    if result.target_inode:
        assert result.target_device == output.stat().st_dev
        assert result.target_inode == output.stat().st_ino


def test_output_rejects_fifo(tmp_path):
    if not hasattr(os, "mkfifo"):
        pytest.skip("FIFO is not supported on this platform")

    output = tmp_path / "output.pipe"
    os.mkfifo(output)
    with pytest.raises(InvalidOutputPathError):
        PathValidator().validate_output(output, overwrite=True)
