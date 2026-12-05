"""Tests for filesystem path validation."""

import pytest

from app.security.errors import (
    FileSizeLimitError,
    InvalidInputFileError,
    InvalidOutputPathError,
)
from app.security.path_validator import PathValidator


def test_validate_existing_input(tmp_path):
    source = tmp_path / "input.pdf"
    source.write_bytes(b"data")

    result = PathValidator().validate_input(source)

    assert result.path == source.resolve()
    assert result.size_bytes == 4


def test_validate_missing_input(tmp_path):
    with pytest.raises(InvalidInputFileError):
        PathValidator().validate_input(tmp_path / "missing.pdf")


def test_validate_directory_as_input(tmp_path):
    with pytest.raises(InvalidInputFileError):
        PathValidator().validate_input(tmp_path)


def test_validate_input_size_limit(tmp_path):
    source = tmp_path / "large.bin"
    source.write_bytes(b"123456")

    with pytest.raises(FileSizeLimitError):
        PathValidator(max_input_bytes=5).validate_input(source)


def test_validate_output_path(tmp_path):
    output = tmp_path / "output.png"

    result = PathValidator().validate_output(output)

    assert result.path == output.resolve()
    assert result.parent == tmp_path.resolve()
    assert not result.exists


def test_validate_output_existing_without_overwrite(tmp_path):
    output = tmp_path / "output.png"
    output.write_bytes(b"existing")

    with pytest.raises(InvalidOutputPathError):
        PathValidator().validate_output(output)


def test_validate_output_existing_with_overwrite(tmp_path):
    output = tmp_path / "output.png"
    output.write_bytes(b"existing")

    result = PathValidator().validate_output(
        output,
        overwrite=True,
    )

    assert result.exists


def test_validate_output_rejects_directory(tmp_path):
    directory = tmp_path / "existing"
    directory.mkdir()

    with pytest.raises(InvalidOutputPathError):
        PathValidator().validate_output(directory)


def test_validate_output_rejects_missing_parent(tmp_path):
    output = tmp_path / "missing" / "output.png"

    with pytest.raises(InvalidOutputPathError):
        PathValidator().validate_output(output)


def test_validate_output_rejects_same_input_output(tmp_path):
    source = tmp_path / "same.pdf"
    source.write_bytes(b"data")

    with pytest.raises(InvalidOutputPathError):
        PathValidator().validate_output(
            source,
            input_path=source,
            overwrite=True,
        )


def test_validate_output_rejects_symlink(tmp_path):
    target = tmp_path / "target.txt"
    target.write_text("safe", encoding="utf-8")

    link = tmp_path / "output.txt"

    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks are not available in this environment")

    with pytest.raises(InvalidOutputPathError):
        PathValidator().validate_output(
            link,
            overwrite=True,
        )


def test_validator_rejects_invalid_size_limit():
    with pytest.raises(ValueError):
        PathValidator(max_input_bytes=0)


def test_validate_output_rejects_broken_symlink(tmp_path):
    link = tmp_path / "broken-link.txt"
    missing_target = tmp_path / "missing-target.txt"

    try:
        link.symlink_to(missing_target)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks are not available in this environment")

    assert link.is_symlink()
    assert not link.exists()

    with pytest.raises(InvalidOutputPathError):
        PathValidator().validate_output(
            link,
            overwrite=True,
        )


def test_validate_output_rejects_hard_link_to_input(tmp_path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"important data")

    output = tmp_path / "output.bin"

    try:
        output.hardlink_to(source)
    except (OSError, NotImplementedError):
        pytest.skip("Hard links are not available in this environment")

    with pytest.raises(InvalidOutputPathError):
        PathValidator().validate_output(
            output,
            input_path=source,
            overwrite=True,
        )


def test_validate_output_rejects_fifo(tmp_path):
    import os
    import stat

    if not hasattr(os, "mkfifo"):
        pytest.skip("FIFO is not supported on this platform")

    output = tmp_path / "output.pipe"
    os.mkfifo(output)

    assert stat.S_ISFIFO(output.lstat().st_mode)

    with pytest.raises(InvalidOutputPathError):
        PathValidator().validate_output(
            output,
            overwrite=True,
        )
