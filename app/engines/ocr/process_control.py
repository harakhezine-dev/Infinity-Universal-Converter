"""Contain the OCR child and any descendants within a killable process tree.

On Windows, a Job Object with KILL_ON_JOB_CLOSE owns the Tesseract process.
On POSIX, Tesseract starts in a new session and the complete process group is
signalled on cancellation or timeout. The module has no third-party dependency.
"""
from __future__ import annotations

import os
import signal
import subprocess
from typing import Any


def process_creation_options() -> dict[str, Any]:
    """Return platform flags that isolate the child from the caller's process group."""
    if os.name == "nt":
        return {
            "creationflags": (
                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        }
    return {"start_new_session": True}


class _PosixProcessGroup:
    def __init__(self, process_id: int) -> None:
        self.process_id = process_id

    def terminate(self) -> None:
        try:
            os.killpg(self.process_id, signal.SIGTERM)
        except ProcessLookupError:
            pass

    def kill(self) -> None:
        try:
            os.killpg(self.process_id, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def close(self) -> None:
        # A child process can outlive its parent. Remove any process still
        # present in the private OCR session when the job is complete.
        self.kill()


class _WindowsJobObject:
    """Own a Windows process in a kill-on-close Job Object."""

    _KILL_ON_JOB_CLOSE = 0x00002000
    _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9

    def __init__(self, process: subprocess.Popen[Any]) -> None:
        if os.name != "nt":
            raise OSError("Windows Job Objects are available only on Windows")

        import ctypes
        from ctypes import wintypes

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_ulonglong),
                ("WriteOperationCount", ctypes.c_ulonglong),
                ("OtherOperationCount", ctypes.c_ulonglong),
                ("ReadTransferCount", ctypes.c_ulonglong),
                ("WriteTransferCount", ctypes.c_ulonglong),
                ("OtherTransferCount", ctypes.c_ulonglong),
            ]

        class BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        self._ctypes = ctypes
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        self._kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        self._kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        self._kernel32.SetInformationJobObject.restype = wintypes.BOOL
        self._kernel32.AssignProcessToJobObject.argtypes = [
            wintypes.HANDLE,
            wintypes.HANDLE,
        ]
        self._kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        self._kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        self._kernel32.TerminateJobObject.restype = wintypes.BOOL
        self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._kernel32.CloseHandle.restype = wintypes.BOOL

        self._handle = self._kernel32.CreateJobObjectW(None, None)
        if not self._handle:
            raise ctypes.WinError(ctypes.get_last_error())

        try:
            limits = EXTENDED_LIMIT_INFORMATION()
            limits.BasicLimitInformation.LimitFlags = self._KILL_ON_JOB_CLOSE
            if not self._kernel32.SetInformationJobObject(
                self._handle,
                self._JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                ctypes.byref(limits),
                ctypes.sizeof(limits),
            ):
                raise ctypes.WinError(ctypes.get_last_error())

            process_handle = getattr(process, "_handle", None)
            if process_handle is None:
                raise OSError("The Windows subprocess does not expose a process handle")
            if not self._kernel32.AssignProcessToJobObject(
                self._handle,
                wintypes.HANDLE(process_handle),
            ):
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            self.close()
            raise

    def terminate(self) -> None:
        if self._handle and not self._kernel32.TerminateJobObject(self._handle, 1):
            raise self._ctypes.WinError(self._ctypes.get_last_error())

    def kill(self) -> None:
        self.terminate()

    def close(self) -> None:
        if self._handle:
            handle, self._handle = self._handle, None
            if not self._kernel32.CloseHandle(handle):
                raise self._ctypes.WinError(self._ctypes.get_last_error())


def attach_process_guard(process: Any) -> _PosixProcessGroup | _WindowsJobObject | None:
    """Attach a real Popen child to the platform process-tree containment primitive.

    Injected unit-test doubles intentionally return no guard; real production
    subprocesses must be Popen instances so their process lifetime is managed.
    """
    if not isinstance(process, subprocess.Popen):
        return None
    if os.name == "nt":
        return _WindowsJobObject(process)
    process_id = getattr(process, "pid", None)
    if isinstance(process_id, int) and process_id > 0:
        return _PosixProcessGroup(process_id)
    raise OSError("The OCR subprocess has no valid process identifier")
