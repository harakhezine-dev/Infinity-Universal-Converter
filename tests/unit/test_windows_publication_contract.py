"""Cross-platform ABI regression tests for the native Windows publisher."""
from __future__ import annotations

import ctypes

import pytest

from app.security import windows_publication as publication


@pytest.mark.parametrize("filename", ["a.bin", "document.bin", "စာတမ်း.pdf"])
def test_rename_information_buffer_matches_native_variable_length_layout(filename):
    encoded = filename.encode("utf-16-le")
    root_handle = 0x1234

    buffer_size = max(
        ctypes.sizeof(publication._FILE_RENAME_INFO_EX),
        publication._FILE_RENAME_INFO_EX.FileName.offset + len(encoded),
    )
    buffer = ctypes.create_string_buffer(buffer_size)
    information = ctypes.cast(
        buffer,
        ctypes.POINTER(publication._FILE_RENAME_INFO_EX),
    ).contents
    information.Flags = 0
    information.Reserved = 0
    information.RootDirectory = root_handle
    information.FileNameLength = len(encoded)
    ctypes.memmove(
        ctypes.addressof(buffer)
        + publication._FILE_RENAME_INFO_EX.FileName.offset,
        encoded,
        len(encoded),
    )

    assert buffer_size == max(
        ctypes.sizeof(publication._FILE_RENAME_INFO_EX),
        publication._FILE_RENAME_INFO_EX.FileName.offset + len(encoded),
    )
    assert information.Flags == 0
    assert information.RootDirectory == root_handle
    assert information.FileNameLength == len(encoded)
    assert ctypes.string_at(
        ctypes.addressof(buffer)
        + publication._FILE_RENAME_INFO_EX.FileName.offset,
        len(encoded),
    ) == encoded
