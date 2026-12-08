"""Run built-in native conversion engines in a bounded child process.

The parent retains input snapshotting, output staging, validation and atomic
publication. Only the parser/renderer/encoder executes in this disposable
process. Requests cross the process boundary as bounded JSON-compatible data;
passwords are sent through multiprocessing IPC, never command-line arguments.
"""
from __future__ import annotations

import json
import multiprocessing
import os
import signal
import time
from pathlib import Path
from typing import Any, Mapping

from app.core.errors import ConversionError

NATIVE_ENGINE_IDS = frozenset({
    "pillow-raster", "pypdf-pdfium", "tesseract-bundled-ocr",
    "tesseract-pdf-ocr", "python-ooxml-extract", "python-text",
})
MAX_WORKER_REQUEST_BYTES = 1024 * 1024
MAX_WORKER_MEMORY_BYTES = 3 * 1024 * 1024 * 1024
MAX_WORKER_OUTPUT_BYTES = 1024 * 1024 * 1024
MAX_WORKER_CPU_SECONDS = 1800
MAX_WORKER_WALL_SECONDS = 1800
TERMINATION_GRACE_SECONDS = 2.0
POLL_INTERVAL_SECONDS = 0.05


def _validate_json_value(value: Any, *, depth: int = 0) -> None:
    if depth > 20:
        raise ConversionError("Conversion options exceed the supported nesting depth")
    if value is None or isinstance(value, (str, bool, int, float)):
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _validate_json_value(item, depth=depth + 1)
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ConversionError("Conversion option keys must be text")
            _validate_json_value(item, depth=depth + 1)
        return
    raise ConversionError("Conversion options contain unsupported process data")


def _apply_posix_limits(memory_limit_bytes: int) -> None:
    if os.name == "nt":
        return
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (memory_limit_bytes, memory_limit_bytes))
    resource.setrlimit(resource.RLIMIT_CPU, (MAX_WORKER_CPU_SECONDS, MAX_WORKER_CPU_SECONDS + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_WORKER_OUTPUT_BYTES, MAX_WORKER_OUTPUT_BYTES))
    resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))


def _worker_entry(payload: dict[str, Any], result_queue: Any, start_event: Any) -> None:
    try:
        if os.name != "nt":
            os.setsid()
        _apply_posix_limits(payload["memory_limit_bytes"])
        if not start_event.wait(15):
            raise RuntimeError("Parent did not authorize worker execution")
        from app.engines.base import ConversionRequest
        from app.engines.builtin import create_default_engine_registry
        registry = create_default_engine_registry()
        engine = registry.get(payload["engine_id"])
        request = ConversionRequest(
            input_path=Path(payload["input_path"]),
            output_path=Path(payload["output_path"]),
            overwrite=False,
            options=payload["options"],
            additional_input_paths=tuple(Path(item) for item in payload["additional_input_paths"]),
        )
        if not engine.can_convert_request(request.input_format, request.output_format, dict(request.options)):
            raise ConversionError("The isolated engine rejected this conversion request")
        result = engine.convert(request)
        result_queue.put({
            "ok": True, "engine_id": result.engine_id,
            "bytes_written": result.bytes_written, "output_path": str(result.output_path),
        })
    except BaseException as exc:
        try:
            result_queue.put({
                "ok": False, "error": str(exc).strip()[:2000] or "Native conversion worker failed",
                "error_type": type(exc).__name__,
            })
        except BaseException:
            pass


class _WindowsWorkerJob:
    """Windows Job Object enforcing process memory and kill-on-close limits."""
    _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
    _LIMIT_PROCESS_USER_TIME = 0x00000002
    _LIMIT_PROCESS_MEMORY = 0x00000100
    _LIMIT_KILL_ON_JOB_CLOSE = 0x00002000

    def __init__(self, process: Any, memory_limit_bytes: int) -> None:
        import ctypes
        from ctypes import wintypes

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_ulonglong), ("WriteOperationCount", ctypes.c_ulonglong),
                ("OtherOperationCount", ctypes.c_ulonglong), ("ReadTransferCount", ctypes.c_ulonglong),
                ("WriteTransferCount", ctypes.c_ulonglong), ("OtherTransferCount", ctypes.c_ulonglong),
            ]
        class BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD),
            ]
        class EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BASIC_LIMIT_INFORMATION), ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        self._ctypes = ctypes
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        self._kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        self._kernel32.SetInformationJobObject.restype = wintypes.BOOL
        self._kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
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
            limits.BasicLimitInformation.LimitFlags = (
                self._LIMIT_PROCESS_USER_TIME | self._LIMIT_PROCESS_MEMORY | self._LIMIT_KILL_ON_JOB_CLOSE
            )
            limits.BasicLimitInformation.PerProcessUserTimeLimit = MAX_WORKER_CPU_SECONDS * 10_000_000
            limits.ProcessMemoryLimit = memory_limit_bytes
            if not self._kernel32.SetInformationJobObject(
                self._handle, self._JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                ctypes.byref(limits), ctypes.sizeof(limits),
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            # multiprocessing.Process stores the native Windows process
            # handle on its Popen backend, not on the Process wrapper itself.
            process_popen = getattr(process, "_popen", None)
            process_handle = getattr(process_popen, "_handle", None)
            if process_handle is None or not self._kernel32.AssignProcessToJobObject(
                self._handle, wintypes.HANDLE(int(process_handle))
            ):
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            self.close()
            raise

    def terminate(self) -> None:
        if self._handle and not self._kernel32.TerminateJobObject(self._handle, 1):
            raise self._ctypes.WinError(self._ctypes.get_last_error())

    def close(self) -> None:
        if self._handle:
            handle, self._handle = self._handle, None
            if not self._kernel32.CloseHandle(handle):
                raise self._ctypes.WinError(self._ctypes.get_last_error())


def _terminate_process_tree(process: Any, windows_job: _WindowsWorkerJob | None) -> None:
    if os.name == "nt":
        if windows_job is not None:
            windows_job.terminate()
        else:
            process.terminate()
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        if process.is_alive():
            process.terminate()
        return
    process.join(TERMINATION_GRACE_SECONDS)
    # Kill the process group even when its leader has exited: descendants may
    # still be alive after handling (or ignoring) SIGTERM.
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def run_engine_isolated(
    engine_id: str, request: Any, *, timeout_seconds: int = MAX_WORKER_WALL_SECONDS,
    memory_limit_bytes: int = MAX_WORKER_MEMORY_BYTES, cancellation_check: Any = None,
) -> Any:
    """Run one built-in engine in a disposable, resource-bounded process."""
    if engine_id not in NATIVE_ENGINE_IDS:
        raise ConversionError(f"Engine is not approved for native isolation: {engine_id}")
    for name, value in (("timeout_seconds", timeout_seconds), ("memory_limit_bytes", memory_limit_bytes)):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer")
    if timeout_seconds > MAX_WORKER_WALL_SECONDS:
        raise ValueError("Worker timeout exceeds the hard wall-clock ceiling")
    if memory_limit_bytes > MAX_WORKER_MEMORY_BYTES:
        raise ValueError("Worker memory limit exceeds the hard memory ceiling")

    options = dict(request.options)
    _validate_json_value(options)
    encoded = json.dumps(options, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_WORKER_REQUEST_BYTES:
        raise ConversionError("Conversion options exceed the worker IPC size limit")
    payload = {
        "engine_id": engine_id, "input_path": str(request.input_path),
        "output_path": str(request.output_path),
        "additional_input_paths": [str(path) for path in request.additional_input_paths],
        "options": options, "memory_limit_bytes": memory_limit_bytes,
    }
    context = multiprocessing.get_context("spawn")
    result_queue = context.Queue(maxsize=1)
    start_event = context.Event()
    process = context.Process(target=_worker_entry, args=(payload, result_queue, start_event), daemon=False)
    windows_job = None
    process_started = False
    started = time.monotonic()
    try:
        process.start()
        process_started = True
        if os.name == "nt":
            try:
                windows_job = _WindowsWorkerJob(process, memory_limit_bytes)
            except BaseException as exc:
                process.terminate()
                process.join(TERMINATION_GRACE_SECONDS)
                raise ConversionError("Could not apply mandatory Windows worker resource limits") from exc
        # The child cannot import or execute an engine until the parent has
        # attached its Windows Job Object. This closes the descendant-spawn race.
        start_event.set()

        while process.is_alive():
            if cancellation_check is not None:
                try:
                    cancellation_check()
                except BaseException:
                    _terminate_process_tree(process, windows_job)
                    process.join(TERMINATION_GRACE_SECONDS)
                    raise
            if time.monotonic() - started > timeout_seconds:
                _terminate_process_tree(process, windows_job)
                process.join(TERMINATION_GRACE_SECONDS)
                raise ConversionError(
                    f"Native conversion worker exceeded {timeout_seconds} seconds and was terminated"
                )
            process.join(POLL_INTERVAL_SECONDS)

        process.join()
        if process.exitcode != 0:
            raise ConversionError(f"Native conversion worker exited unexpectedly (exit code {process.exitcode})")
        try:
            message = result_queue.get(timeout=2)
        except Exception as exc:
            raise ConversionError("Native conversion worker exited without returning a result") from exc
        if not message.get("ok"):
            raise ConversionError(
                f"{message.get('error_type', 'WorkerError')}: {message.get('error', 'Native conversion worker failed')}"
            )
        if message.get("engine_id") != engine_id:
            raise ConversionError("Native worker returned an unexpected engine identifier")
        from app.engines.base import ConversionResult
        return ConversionResult(
            input_path=request.input_path, output_path=request.output_path,
            engine_id=engine_id, bytes_written=message["bytes_written"],
        )
    finally:
        if process_started and process.is_alive():
            _terminate_process_tree(process, windows_job)
            process.join(TERMINATION_GRACE_SECONDS)
        if windows_job is not None:
            windows_job.close()
        result_queue.close()
        result_queue.join_thread()
