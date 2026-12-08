"""Security regression tests for path validation and input snapshots."""
import logging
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



def test_partial_snapshot_cleanup_failure_is_diagnosed(tmp_path, monkeypatch, caplog):
    source = tmp_path / "source.bin"
    source.write_bytes(b"1234")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    original_unlink = Path.unlink
    import app.security.path_validator as path_validator

    original_mkstemp = path_validator.tempfile.mkstemp

    def append_after_input_open(*args, **kwargs):
        # snapshot_input has already opened and sized the input. Grow it
        # before copying so the size guard fails after mkstemp has created
        # the partial snapshot that cleanup must remove.
        with source.open("ab") as stream:
            stream.write(b"56789")
        return original_mkstemp(*args, **kwargs)

    monkeypatch.setattr(path_validator.tempfile, "mkstemp", append_after_input_open)

    def deny_partial_snapshot_unlink(path, *args, **kwargs):
        if path.parent == workspace and path.name.startswith("input-"):
            raise PermissionError("simulated locked snapshot")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", deny_partial_snapshot_unlink)
    with caplog.at_level(logging.ERROR, logger="infinity_converter"):
        with pytest.raises(FileSizeLimitError):
            PathValidator(max_input_bytes=5).snapshot_input(source, workspace)

    partial = list(workspace.glob("input-*"))
    assert len(partial) == 1
    assert "Could not remove a partial private input snapshot" in caplog.text
    assert "containing temporary workspace" in caplog.text

    monkeypatch.setattr(Path, "unlink", original_unlink)
    original_unlink(partial[0])


@pytest.mark.skipif(os.name != "nt", reason="Windows no-reparse input-open regression")
def test_windows_reparse_substitution_during_open_is_rejected(tmp_path, monkeypatch):
    from app.security import windows_publication

    source = tmp_path / "source.txt"
    moved = tmp_path / "original-source.txt"
    target = tmp_path / "target.txt"
    source.write_text("original", encoding="utf-8")
    target.write_text("target", encoding="utf-8")

    original_open_handle = windows_publication._open_handle
    substituted = False

    def substitute_with_reparse(kernel32, path, *, access, flags, share):
        nonlocal substituted
        if Path(path) == source and flags & windows_publication._FILE_FLAG_OPEN_REPARSE_POINT:
            source.rename(moved)
            try:
                source.symlink_to(target)
            except OSError:
                moved.rename(source)
                pytest.skip("Windows symlink creation is not enabled")
            substituted = True
        return original_open_handle(
            kernel32,
            path,
            access=access,
            flags=flags,
            share=share,
        )

    monkeypatch.setattr(
        windows_publication,
        "_open_handle",
        substitute_with_reparse,
    )

    with pytest.raises(InvalidInputFileError):
        PathValidator().validate_input(source)

    assert substituted
    assert moved.read_text(encoding="utf-8") == "original"
    assert source.is_symlink()
