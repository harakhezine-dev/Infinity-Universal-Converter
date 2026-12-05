"""Handle-relative Windows filesystem operations for safe publication.

Windows paths are not directory-descriptor-relative in the Python standard
library. This module uses Win32 handles so publication is anchored to the
validated destination directory rather than resolving its path a second time.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
from typing import Any


_FILE_READ_ATTRIBUTES = 0x00000080
_FILE_TRAVERSE = 0x00000020
_FILE_LIST_DIRECTORY = 0x00000001
_FILE_ADD_FILE = 0x00000002
_DELETE = 0x00010000
_GENERIC_READ = 0x80000000

_FILE_SHARE_READ = 0x00000001
_FILE_SHARE_WRITE = 0x00000002

_OPEN_EXISTING = 3
_FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000

_FILE_ATTRIBUTE_DIRECTORY = 0x00000010
_FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400

_FILE_RENAME_INFO_CLASS = 3  # FileRenameInfo
_ERROR_FILE_EXISTS = 80
_ERROR_ALREADY_EXISTS = 183
_ERROR_INVALID_PARAMETER = 87
_ERROR_INVALID_FUNCTION = 1
_ERROR_NOT_SUPPORTED = 50


class _FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", ctypes.c_uint32),
        ("dwHighDateTime", ctypes.c_uint32),
    ]


class _BY_HANDLE_FILE_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("dwFileAttributes", ctypes.c_uint32),
        ("ftCreationTime", _FILETIME),
        ("ftLastAccessTime", _FILETIME),
        ("ftLastWriteTime", _FILETIME),
        ("dwVolumeSerialNumber", ctypes.c_uint32),
        ("nFileSizeHigh", ctypes.c_uint32),
        ("nFileSizeLow", ctypes.c_uint32),
        ("nNumberOfLinks", ctypes.c_uint32),
        ("nFileIndexHigh", ctypes.c_uint32),
        ("nFileIndexLow", ctypes.c_uint32),
    ]


class _FILE_ID_INFO(ctypes.Structure):
    _fields_ = [
        ("VolumeSerialNumber", ctypes.c_uint64),
        ("FileId", ctypes.c_uint8 * 16),
    ]


class _FILE_RENAME_INFO(ctypes.Structure):
    _fields_ = [
        ("ReplaceIfExists", ctypes.c_uint8),
        ("RootDirectory", ctypes.c_void_p),
        ("FileNameLength", ctypes.c_uint32),
        ("FileName", ctypes.c_wchar * 1),
    ]


def _kernel32() -> Any:
    if os.name != "nt":
        raise OSError("Windows handle operations are available only on Windows")

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = (
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
    )
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.GetFileInformationByHandle.argtypes = (
        ctypes.c_void_p,
        ctypes.POINTER(_BY_HANDLE_FILE_INFORMATION),
    )
    kernel32.GetFileInformationByHandle.restype = ctypes.c_int
    kernel32.GetFileInformationByHandleEx.argtypes = (
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
    )
    kernel32.GetFileInformationByHandleEx.restype = ctypes.c_int
    kernel32.SetFileInformationByHandle.argtypes = (
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
    )
    kernel32.SetFileInformationByHandle.restype = ctypes.c_int
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    kernel32.CloseHandle.restype = ctypes.c_int
    return kernel32


def _open_handle(
    kernel32: Any,
    path: Path,
    *,
    access: int,
    share: int,
    flags: int = _FILE_FLAG_OPEN_REPARSE_POINT,
) -> int:
    handle = kernel32.CreateFileW(
        str(path),
        access,
        share,
        None,
        _OPEN_EXISTING,
        flags,
        None,
    )
    invalid_handle = ctypes.c_void_p(-1).value
    if handle in (None, invalid_handle):
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def _identity_from_handle(
    kernel32: Any,
    handle: int,
) -> tuple[int, int, int, int]:
    """Return (device, file id, attributes, size) using Python-compatible IDs."""
    basic = _BY_HANDLE_FILE_INFORMATION()
    if not kernel32.GetFileInformationByHandle(handle, ctypes.byref(basic)):
        raise ctypes.WinError(ctypes.get_last_error())

    size = (int(basic.nFileSizeHigh) << 32) | int(basic.nFileSizeLow)
    file_id_info = _FILE_ID_INFO()
    if kernel32.GetFileInformationByHandleEx(
        handle,
        18,  # FileIdInfo
        ctypes.byref(file_id_info),
        ctypes.sizeof(file_id_info),
    ):
        raw_id = bytes(file_id_info.FileId)
        inode = int.from_bytes(raw_id[:8], "little") | (
            int.from_bytes(raw_id[8:], "little") << 64
        )
        device = int(file_id_info.VolumeSerialNumber)
    else:
        error = ctypes.get_last_error()
        if error not in (
            _ERROR_INVALID_PARAMETER,
            _ERROR_INVALID_FUNCTION,
            _ERROR_NOT_SUPPORTED,
        ):
            raise ctypes.WinError(error)
        inode = (int(basic.nFileIndexHigh) << 32) | int(
            basic.nFileIndexLow
        )
        device = int(basic.dwVolumeSerialNumber)

    if not device or not inode:
        raise OSError("Filesystem did not provide a stable Windows file identity")

    return device, inode, int(basic.dwFileAttributes), size


def rename_file_no_replace_relative(
    *,
    source: Path,
    parent: Path,
    destination_name: str,
    expected_source_device: int,
    expected_source_inode: int,
    expected_source_size: int,
    expected_parent_device: int,
    expected_parent_inode: int,
) -> None:
    """Atomically rename a file into a pinned Windows directory, without replace.

    The source handle denies new write/delete opens while the rename is being
    committed. The destination directory handle denies directory renames and
    is supplied as FILE_RENAME_INFO.RootDirectory. ReplaceIfExists is FALSE,
    so a concurrently created destination is never overwritten.
    """
    if (
        not destination_name
        or destination_name in {".", ".."}
        or any(char in destination_name for char in ("/", "\\", ":"))
        or "\x00" in destination_name
    ):
        raise OSError("Unsafe Windows destination leaf name")

    name_bytes = destination_name.encode("utf-16-le")
    if not name_bytes or len(name_bytes) > 0xFFFFFFFF:
        raise OSError("Invalid Windows destination name length")

    kernel32 = _kernel32()
    parent_handle: int | None = None
    source_handle: int | None = None
    try:
        # FILE_SHARE_DELETE is intentionally omitted: while this handle is
        # alive, other processes cannot rename or remove the pinned directory.
        parent_handle = _open_handle(
            kernel32,
            parent,
            access=(
                _FILE_READ_ATTRIBUTES
                | _FILE_TRAVERSE
                | _FILE_LIST_DIRECTORY
                | _FILE_ADD_FILE
            ),
            share=_FILE_SHARE_READ | _FILE_SHARE_WRITE,
            flags=(
                _FILE_FLAG_OPEN_REPARSE_POINT
                | _FILE_FLAG_BACKUP_SEMANTICS
            ),
        )
        (
            parent_device,
            parent_inode,
            parent_attributes,
            _parent_size,
        ) = _identity_from_handle(kernel32, parent_handle)
        if (
            not parent_attributes & _FILE_ATTRIBUTE_DIRECTORY
            or parent_attributes & _FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise OSError("Validated output parent is not a regular directory")
        if (parent_device, parent_inode) != (
            expected_parent_device,
            expected_parent_inode,
        ):
            raise OSError("Output directory identity changed before publication")

        # The private stage must not be writable or movable after it is pinned.
        source_handle = _open_handle(
            kernel32,
            source,
            access=_GENERIC_READ | _FILE_READ_ATTRIBUTES | _DELETE,
            share=_FILE_SHARE_READ,
        )
        (
            source_device,
            source_inode,
            source_attributes,
            source_size,
        ) = _identity_from_handle(kernel32, source_handle)
        if (
            source_attributes
            & (_FILE_ATTRIBUTE_DIRECTORY | _FILE_ATTRIBUTE_REPARSE_POINT)
        ):
            raise OSError("Staged output is not a regular non-reparse file")
        if (source_device, source_inode) != (
            expected_source_device,
            expected_source_inode,
        ) or source_size != expected_source_size:
            raise OSError("Staged output identity changed before publication")

        # FILE_RENAME_INFO has native pointer alignment. Build its buffer using
        # ctypes field offsets instead of assuming a 32- or 64-bit layout.
        name_offset = _FILE_RENAME_INFO.FileName.offset
        # Keep a trailing UTF-16 NUL for Windows filesystem implementations;
        # FileNameLength still excludes the terminator as documented.
        buffer_size = name_offset + len(name_bytes) + 2
        rename_info = ctypes.create_string_buffer(buffer_size)
        ctypes.c_uint8.from_buffer(
            rename_info, _FILE_RENAME_INFO.ReplaceIfExists.offset
        ).value = 0
        ctypes.c_void_p.from_buffer(
            rename_info, _FILE_RENAME_INFO.RootDirectory.offset
        ).value = parent_handle
        ctypes.c_uint32.from_buffer(
            rename_info, _FILE_RENAME_INFO.FileNameLength.offset
        ).value = len(name_bytes)
        ctypes.memmove(
            ctypes.addressof(rename_info) + name_offset,
            name_bytes + b"\\x00\\x00",
            len(name_bytes) + 2,
        )

        if not kernel32.SetFileInformationByHandle(
            source_handle,
            _FILE_RENAME_INFO_CLASS,
            ctypes.cast(rename_info, ctypes.c_void_p),
            buffer_size,
        ):
            error = ctypes.get_last_error()
            if error in (_ERROR_FILE_EXISTS, _ERROR_ALREADY_EXISTS):
                raise FileExistsError(
                    error,
                    "Output file was created by another process",
                    str(parent / destination_name),
                )
            raise ctypes.WinError(error)
    finally:
        if source_handle is not None:
            kernel32.CloseHandle(source_handle)
        if parent_handle is not None:
            kernel32.CloseHandle(parent_handle)
