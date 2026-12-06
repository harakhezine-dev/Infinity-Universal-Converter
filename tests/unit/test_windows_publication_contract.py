"""Cross-platform ABI regression tests for the native Windows publisher."""
from __future__ import annotations

import ctypes

import pytest

from app.security import windows_publication as publication


@pytest.mark.parametrize("filename", ["a.bin", "document.bin", "စာတမ်း.pdf"])
def test_rename_information_buffer_matches_native_variable_length_layout(filename):
    root_handle = 0x1234
    encoded = filename.encode("utf-16-le")

    buffer, buffer_size = publication._build_rename_information_buffer(
        root_handle,
        filename,
    )
    information = ctypes.cast(
        buffer,
        ctypes.POINTER(publication._FILE_RENAME_INFO),
    ).contents

    name_offset = publication._FILE_RENAME_INFO.FileName.offset
    expected_payload = encoded + b"\x00\x00"
    assert publication._FILE_RENAME_INFO.RootDirectory.offset == 8
    assert publication._FILE_RENAME_INFO.FileNameLength.offset == 16
    assert name_offset == 20
    assert buffer_size == max(
        ctypes.sizeof(publication._FILE_RENAME_INFO),
        name_offset + len(expected_payload),
    )
    assert information.ReplaceIfExists == 0
    assert information.RootDirectory == root_handle
    assert information.FileNameLength == len(encoded)
    assert ctypes.string_at(
        ctypes.addressof(buffer) + name_offset,
        len(expected_payload),
    ) == expected_payload


def test_rename_information_buffer_rejects_empty_name():
    with pytest.raises(ValueError, match="non-empty UTF-16"):
        publication._build_rename_information_buffer(0x1234, "")


def test_uses_native_file_rename_information_class_for_no_replace_operation():
    assert publication._FILE_RENAME_INFORMATION_CLASS == 10


def test_destination_directory_requests_file_add_file_access():
    assert publication._FILE_ADD_FILE == 0x00000002
