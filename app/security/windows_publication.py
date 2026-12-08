"""Handle-relative, no-replace publication for Windows filesystems.

The source file and destination directory are opened as Windows handles.
NtSetInformationFile(FileRenameInformation) renames the opened file relative
to the pinned destination-directory handle. This avoids resolving the
destination parent again at the final publication step.
"""
from __future__ import annotations

import ctypes
import os
import stat
from pathlib import Path
from typing import Any


_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
_GENERIC_READ = 0x80000000
_DELETE = 0x00010000
_FILE_READ_ATTRIBUTES = 0x00000080
_FILE_ADD_FILE = 0x00000002
_FILE_TRAVERSE = 0x00000020
_FILE_SHARE_READ = 0x00000001
_FILE_SHARE_WRITE = 0x00000002
_FILE_SHARE_DELETE = 0x00000004
_OPEN_EXISTING = 3
_FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
_FILE_ATTRIBUTE_DIRECTORY = 0x00000010
_FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400
_FILE_RENAME_INFORMATION_CLASS = 10
_FILE_DISPOSITION_INFORMATION = 4
_ERROR_FILE_EXISTS = 80
_ERROR_ALREADY_EXISTS = 183


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_ulong), ("dwHighDateTime", ctypes.c_ulong)]


class _BY_HANDLE_FILE_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("dwFileAttributes", ctypes.c_ulong),
        ("ftCreationTime", _FILETIME),
        ("ftLastAccessTime", _FILETIME),
        ("ftLastWriteTime", _FILETIME),
        ("dwVolumeSerialNumber", ctypes.c_ulong),
        ("nFileSizeHigh", ctypes.c_ulong),
        ("nFileSizeLow", ctypes.c_ulong),
        ("nNumberOfLinks", ctypes.c_ulong),
        ("nFileIndexHigh", ctypes.c_ulong),
        ("nFileIndexLow", ctypes.c_ulong),
    ]


class _FILE_RENAME_INFO(ctypes.Structure):
    # FILE_RENAME_INFO for SetFileInformationByHandle(FileRenameInfo):
    # BOOLEAN ReplaceIfExists; HANDLE RootDirectory;
    # DWORD FileNameLength; WCHAR FileName[1].
    _fields_ = [
        ("ReplaceIfExists", ctypes.c_ubyte),
        ("RootDirectory", ctypes.c_void_p),
        ("FileNameLength", ctypes.c_uint32),
        # WCHAR is always a 16-bit UTF-16 code unit, even on POSIX hosts.
        ("FileName", ctypes.c_uint16 * 1),
    ]


class _IO_STATUS_BLOCK(ctypes.Structure):
    """Native I/O completion status returned by NtSetInformationFile."""

    _fields_ = [
        ("Status", ctypes.c_void_p),
        ("Information", ctypes.c_size_t),
    ]


class _FILE_DISPOSITION_INFO(ctypes.Structure):
    _fields_ = [("DeleteFile", ctypes.c_ubyte)]


def _load_kernel32() -> Any:
    if os.name != "nt":
        raise OSError("Windows handle-relative publication is only available on Windows")

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = (
        ctypes.c_wchar_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_void_p,
    )
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.GetFileInformationByHandle.argtypes = (
        ctypes.c_void_p,
        ctypes.POINTER(_BY_HANDLE_FILE_INFORMATION),
    )
    kernel32.GetFileInformationByHandle.restype = ctypes.c_int
    kernel32.SetFileInformationByHandle.argtypes = (
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_ulong,
    )
    kernel32.SetFileInformationByHandle.restype = ctypes.c_int
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    kernel32.CloseHandle.restype = ctypes.c_int
    return kernel32


def _raise_last_error(operation: str, path: Path) -> None:
    error_code = ctypes.get_last_error()
    message = ctypes.FormatError(error_code).strip() or operation
    if error_code in (_ERROR_FILE_EXISTS, _ERROR_ALREADY_EXISTS):
        raise FileExistsError(error_code, message, str(path))
    raise OSError(error_code, f"{operation}: {message}", str(path))


def _open_handle(
    kernel32: Any,
    path: Path,
    *,
    access: int,
    flags: int,
    share: int,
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
    if handle is None or handle == _INVALID_HANDLE_VALUE:
        _raise_last_error("Could not open a filesystem object without following reparse points", path)
    return int(handle)


def _file_information(kernel32: Any, handle: int, path: Path) -> _BY_HANDLE_FILE_INFORMATION:
    information = _BY_HANDLE_FILE_INFORMATION()
    if not kernel32.GetFileInformationByHandle(handle, ctypes.byref(information)):
        _raise_last_error("Could not inspect the opened filesystem object", path)
    return information


def _identity(information: _BY_HANDLE_FILE_INFORMATION) -> tuple[int, int]:
    file_index = (int(information.nFileIndexHigh) << 32) | int(information.nFileIndexLow)
    return int(information.dwVolumeSerialNumber), file_index


def get_windows_file_identity(
    path: Path | str,
    *,
    expect_directory: bool,
) -> tuple[int, int]:
    """Capture a stable Win32 volume/file-index identity for a path.

    Python's Windows stat identity fields are not assumed to be directly
    interchangeable with BY_HANDLE_FILE_INFORMATION. Both the baseline and
    final opened handle are therefore compared using this same native API.
    """
    target = Path(path)
    flags = _FILE_FLAG_OPEN_REPARSE_POINT
    if expect_directory:
        flags |= _FILE_FLAG_BACKUP_SEMANTICS

    kernel32 = _load_kernel32()
    handle = _open_handle(
        kernel32,
        target,
        access=_FILE_READ_ATTRIBUTES,
        flags=flags,
        share=_FILE_SHARE_READ | _FILE_SHARE_WRITE | _FILE_SHARE_DELETE,
    )
    try:
        information = _file_information(kernel32, handle, target)
        attributes = int(information.dwFileAttributes)
        if attributes & _FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError(f"Filesystem reparse points are not permitted: {target}")
        is_directory = bool(attributes & _FILE_ATTRIBUTE_DIRECTORY)
        if is_directory != expect_directory:
            raise OSError(f"Unexpected filesystem object type: {target}")
        identity = _identity(information)
        if not identity[1]:
            raise OSError(f"Filesystem identity is unavailable: {target}")
        return identity
    finally:
        kernel32.CloseHandle(handle)


def open_windows_regular_file(path: Path | str):
    """Open a regular Windows file without following reparse points.

    O_NOFOLLOW is not a reliable Windows no-follow primitive. Open the file
    with FILE_FLAG_OPEN_REPARSE_POINT, inspect the object through that handle,
    convert the handle to a Python descriptor, then compare the path's native
    identity again before returning the live stream to the caller.
    """
    if os.name != "nt":
        raise OSError("Windows no-reparse input opening is only available on Windows")

    import msvcrt

    target = Path(path)
    kernel32 = _load_kernel32()
    handle: int | None = _open_handle(
        kernel32,
        target,
        access=_GENERIC_READ | _FILE_READ_ATTRIBUTES,
        flags=_FILE_FLAG_OPEN_REPARSE_POINT,
        share=_FILE_SHARE_READ | _FILE_SHARE_WRITE | _FILE_SHARE_DELETE,
    )
    try:
        information = _file_information(kernel32, handle, target)
        attributes = int(information.dwFileAttributes)
        if attributes & _FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError(f"Input reparse points are not permitted: {target}")
        if attributes & (_FILE_ATTRIBUTE_DIRECTORY | 0x00000040):
            raise OSError(f"Input must be a regular file, not a directory or device: {target}")

        expected_identity = _identity(information)
        if not expected_identity[1]:
            raise OSError(f"Input file identity is unavailable: {target}")
        expected_size = (int(information.nFileSizeHigh) << 32) | int(information.nFileSizeLow)

        descriptor = msvcrt.open_osfhandle(
            handle,
            os.O_RDONLY | getattr(os, "O_BINARY", 0),
        )
        handle = None  # The CRT descriptor now owns the native handle.
        stream = os.fdopen(descriptor, "rb")
        try:
            opened = os.fstat(stream.fileno())
            if not stat.S_ISREG(opened.st_mode) or opened.st_size != expected_size:
                raise OSError(f"Opened input file metadata is inconsistent: {target}")
            if get_windows_file_identity(target, expect_directory=False) != expected_identity:
                raise OSError(f"Input path changed or became a reparse point while opening: {target}")
            return stream
        except BaseException:
            stream.close()
            raise
    finally:
        if handle is not None:
            kernel32.CloseHandle(handle)


def _build_rename_information_buffer(
    destination_directory_handle: int,
    destination_name: str,
):
    """Build a variable-length Win32 FILE_RENAME_INFO buffer.

    FileRenameInfo uses ReplaceIfExists=FALSE to preserve no-replace
    semantics while resolving a simple filename against the pinned
    destination-directory handle. A trailing NUL is included defensively;
    FileNameLength intentionally excludes that terminator, as documented.
    """
    encoded_name = destination_name.encode("utf-16-le")
    if not encoded_name or len(encoded_name) % 2:
        raise ValueError("Windows rename filename must be non-empty UTF-16 data")

    name_offset = _FILE_RENAME_INFO.FileName.offset
    terminated_name = encoded_name + b"\x00\x00"
    buffer_size = max(
        ctypes.sizeof(_FILE_RENAME_INFO),
        name_offset + len(terminated_name),
    )
    buffer = ctypes.create_string_buffer(buffer_size)
    information = ctypes.cast(
        buffer,
        ctypes.POINTER(_FILE_RENAME_INFO),
    ).contents

    information.ReplaceIfExists = 0
    information.RootDirectory = destination_directory_handle
    information.FileNameLength = len(encoded_name)
    ctypes.memmove(
        ctypes.addressof(buffer) + name_offset,
        terminated_name,
        len(terminated_name),
    )
    return buffer, buffer_size


def _rename_relative(
    kernel32: Any,
    source_handle: int,
    destination_directory_handle: int,
    destination_name: str,
    destination_path: Path,
) -> None:
    """Rename without replacement relative to a pinned directory handle.

    The Win32 SetFileInformationByHandle wrapper rejects a non-NULL
    RootDirectory with ERROR_INVALID_PARAMETER on supported Windows runners.
    NtSetInformationFile accepts the same native FILE_RENAME_INFORMATION
    buffer and honours the directory handle, preserving handle-relative
    publication instead of falling back to a race-prone path-based rename.
    """
    buffer, buffer_size = _build_rename_information_buffer(
        destination_directory_handle,
        destination_name,
    )
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtSetInformationFile.argtypes = (
        ctypes.c_void_p,
        ctypes.POINTER(_IO_STATUS_BLOCK),
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_int,
    )
    ntdll.NtSetInformationFile.restype = ctypes.c_long
    ntdll.RtlNtStatusToDosError.argtypes = (ctypes.c_long,)
    ntdll.RtlNtStatusToDosError.restype = ctypes.c_ulong

    io_status = _IO_STATUS_BLOCK()
    status = int(
        ntdll.NtSetInformationFile(
            ctypes.c_void_p(source_handle),
            ctypes.byref(io_status),
            buffer,
            buffer_size,
            _FILE_RENAME_INFORMATION_CLASS,
        )
    )
    # NT_SUCCESS(status) is true for all non-negative NTSTATUS values.
    if status >= 0:
        return

    dos_error = int(ntdll.RtlNtStatusToDosError(status))
    message = ctypes.FormatError(dos_error).strip() or (
        "Native file rename failed"
    )
    if dos_error in (_ERROR_FILE_EXISTS, _ERROR_ALREADY_EXISTS):
        raise FileExistsError(dos_error, message, str(destination_path))
    raise OSError(
        dos_error,
        (
            "Could not atomically publish the converted output "
            f"(NTSTATUS=0x{status & 0xFFFFFFFF:08X}): {message}"
        ),
        str(destination_path),
    )


def _delete_open_file(kernel32: Any, handle: int, path: Path) -> None:
    """Mark the opened file for deletion without resolving its path again."""
    information = _FILE_DISPOSITION_INFO(DeleteFile=1)
    if not kernel32.SetFileInformationByHandle(
        handle,
        _FILE_DISPOSITION_INFORMATION,
        ctypes.byref(information),
        ctypes.sizeof(information),
    ):
        _raise_last_error("Could not remove output after destination-directory replacement", path)


def publish_no_replace(
    staged_output: Path | str,
    destination_path: Path | str,
    *,
    expected_parent_identity: tuple[int, int],
    expected_stage_identity: tuple[int, int],
) -> None:
    """Publish a verified staged file using pinned Windows file handles.

    Existing destinations are never replaced. The caller must pass the device
    and file identities captured before conversion began. Any identity mismatch,
    reparse point, special file, or unexpected target causes a fail-closed error.
    """
    staged = Path(staged_output)
    destination = Path(destination_path)
    parent = destination.parent
    name = destination.name

    if (
        not name
        or name in {".", ".."}
        or "\x00" in name
        or Path(name).name != name
        or "/" in name
        or "\\" in name
        or any(character in name for character in '<>:"|?*')
        or any(ord(character) < 32 for character in name)
        or name.endswith((" ", "."))
        or name.split(".", 1)[0].upper() in {
            "CON", "PRN", "AUX", "NUL",
            *(f"COM{index}" for index in range(1, 10)),
            *(f"LPT{index}" for index in range(1, 10)),
        }
    ):
        raise ValueError("Destination must have a valid plain Windows filename component")
    if (
        len(expected_parent_identity) != 2
        or len(expected_stage_identity) != 2
        or not expected_parent_identity[1]
        or not expected_stage_identity[1]
    ):
        raise OSError("Filesystem does not expose stable identities required for publication")

    kernel32 = _load_kernel32()
    parent_handle: int | None = None
    stage_handle: int | None = None
    try:
        # Reject a reparse point before opening. FILE_ADD_FILE is required to
        # create the new directory entry; traverse/read-attributes support the
        # pinned directory-handle validation. The handle itself is opened
        # without OPEN_REPARSE_POINT because the relative rename target open
        # uses this directory as RootDirectory. Its native file ID must match
        # the no-follow identity captured during initial output validation.
        parent_path_info = parent.lstat()
        if (
            not stat.S_ISDIR(parent_path_info.st_mode)
            or getattr(parent_path_info, "st_file_attributes", 0)
            & _FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise OSError("Destination parent is not a real directory")

        parent_handle = _open_handle(
            kernel32,
            parent,
            access=_FILE_ADD_FILE | _FILE_TRAVERSE | _FILE_READ_ATTRIBUTES,
            flags=_FILE_FLAG_BACKUP_SEMANTICS,
            share=_FILE_SHARE_READ | _FILE_SHARE_WRITE | _FILE_SHARE_DELETE,
        )
        parent_information = _file_information(kernel32, parent_handle, parent)
        parent_attributes = int(parent_information.dwFileAttributes)
        if not parent_attributes & _FILE_ATTRIBUTE_DIRECTORY:
            raise OSError("Destination parent is not a directory")
        if parent_attributes & _FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError("Destination parent is a reparse point")
        if _identity(parent_information) != tuple(map(int, expected_parent_identity)):
            raise OSError("Destination parent identity changed before publication")

        # Re-check the path after opening the target-following directory handle.
        # If it was swapped for a reparse point during open, reject it before
        # any rename can be attempted.
        parent_path_after_open = parent.lstat()
        if (
            not stat.S_ISDIR(parent_path_after_open.st_mode)
            or getattr(parent_path_after_open, "st_file_attributes", 0)
            & _FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise OSError("Destination parent became a reparse point")

        stage_handle = _open_handle(
            kernel32,
            staged,
            access=_GENERIC_READ | _DELETE | _FILE_READ_ATTRIBUTES,
            flags=_FILE_FLAG_OPEN_REPARSE_POINT,
            # Deny new write/delete handles while the verified file is renamed.
            share=_FILE_SHARE_READ,
        )
        stage_information = _file_information(kernel32, stage_handle, staged)
        stage_attributes = int(stage_information.dwFileAttributes)
        if stage_attributes & (
            _FILE_ATTRIBUTE_DIRECTORY | _FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise OSError("Staged output is a directory or reparse point")
        if _identity(stage_information) != tuple(map(int, expected_stage_identity)):
            raise OSError("Staged output identity changed before publication")

        _rename_relative(
            kernel32,
            stage_handle,
            parent_handle,
            name,
            destination,
        )

        published_information = _file_information(kernel32, stage_handle, destination)
        if _identity(published_information) != _identity(stage_information):
            raise OSError("Published output identity does not match the verified staged file")

        # Detect a directory-path swap that happened after the handle was opened.
        # The rename itself remained anchored to the original directory handle;
        # delete the just-published file by handle rather than leave an output
        # in a directory that is no longer reachable by the requested path.
        try:
            parent_after_identity = get_windows_file_identity(
                parent,
                expect_directory=True,
            )
        except OSError:
            parent_after_identity = None
        if parent_after_identity != tuple(map(int, expected_parent_identity)):
            try:
                _delete_open_file(kernel32, stage_handle, destination)
            except OSError as cleanup_error:
                raise OSError(
                    "Destination directory changed during publication; "
                    "the output remains in the original directory and requires recovery"
                ) from cleanup_error
            raise OSError(
                "Destination directory changed during publication; output was discarded"
            )
    finally:
        if stage_handle is not None:
            kernel32.CloseHandle(stage_handle)
        if parent_handle is not None:
            kernel32.CloseHandle(parent_handle)
