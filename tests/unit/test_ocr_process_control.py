"""Platform process-tree cancellation tests for the bundled OCR runtime."""
from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

from app.engines.ocr.process_control import (
    attach_process_guard,
    process_creation_options,
)


def test_process_creation_options_isolate_ocr_child():
    options = process_creation_options()
    if os.name == "nt":
        assert options["creationflags"] & subprocess.CREATE_NEW_PROCESS_GROUP
        assert options["creationflags"] & subprocess.CREATE_NO_WINDOW
    else:
        assert options == {"start_new_session": True}


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object API")
def test_windows_job_object_terminates_owned_process_tree(tmp_path):
    import ctypes
    from ctypes import wintypes

    child_pid_file = tmp_path / "descendant.pid"
    child_code = "import time; time.sleep(60)"
    parent_code = (
        "import subprocess,sys,time; "
        "sys.stdin.readline(); "
        "child=subprocess.Popen([sys.executable,'-c'," + repr(child_code) + "]); "
        "open(sys.argv[1],'w',encoding='ascii').write(str(child.pid)); "
        "time.sleep(60)"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", parent_code, str(child_pid_file)],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    guard = None
    child_pid = None
    try:
        guard = attach_process_guard(process)
        assert guard is not None
        assert process.stdin is not None
        process.stdin.write(b"start\n")
        process.stdin.flush()

        # File creation can become visible before the buffered PID write is
        # readable. Wait for a complete decimal PID, not just path existence.
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise AssertionError("The OCR launcher exited before spawning its child")
            try:
                pid_text = child_pid_file.read_text(encoding="ascii").strip()
            except (OSError, UnicodeError):
                pid_text = ""
            if pid_text.isdecimal():
                child_pid = int(pid_text)
                break
            time.sleep(0.05)
        if child_pid is None:
            raise AssertionError("The OCR launcher did not publish a readable descendant PID")

        guard.terminate()
        process.wait(timeout=10)
        assert process.poll() is not None

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        synchronize = 0x00100000
        child_handle = kernel32.OpenProcess(synchronize, False, child_pid)
        if child_handle:
            try:
                assert kernel32.WaitForSingleObject(child_handle, 5000) == 0
            finally:
                kernel32.CloseHandle(child_handle)
        else:
            # A process object may already have been removed after exit.
            assert ctypes.get_last_error() in {6, 87, 1168}
    finally:
        if process.stdin is not None:
            process.stdin.close()
        if guard is not None:
            guard.close()
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
def test_posix_process_group_guard_terminates_owned_process():
    process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    guard = None
    try:
        guard = attach_process_guard(process)
        assert guard is not None
        guard.terminate()
        process.wait(timeout=10)
        assert process.poll() is not None
    finally:
        if guard is not None:
            guard.close()
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
