"""Acceptance tests for native conversion process isolation."""
from __future__ import annotations

from pathlib import Path
import os
import pytest

from app.core.errors import ConversionError
from app.engines.base import ConversionRequest
from app.workers.native_engine import (
    MAX_WORKER_MEMORY_BYTES, MAX_WORKER_WALL_SECONDS, run_engine_isolated,
)


def test_native_worker_runs_builtin_text_engine_in_child_process(tmp_path):
    source = tmp_path / "source.txt"
    output = tmp_path / "result.md"
    source.write_text("Infinity worker isolation", encoding="utf-8")
    result = run_engine_isolated("python-text", ConversionRequest(source, output), timeout_seconds=30)
    assert result.engine_id == "python-text"
    assert "Infinity worker isolation" in output.read_text(encoding="utf-8")


def test_native_worker_rejects_unapproved_engine(tmp_path):
    with pytest.raises(ConversionError, match="not approved"):
        run_engine_isolated("third-party-plugin", ConversionRequest(tmp_path / "in.txt", tmp_path / "out.md"))


@pytest.mark.parametrize("value", [True, 0, -1, MAX_WORKER_WALL_SECONDS + 1])
def test_native_worker_rejects_invalid_timeout(tmp_path, value):
    with pytest.raises(ValueError):
        run_engine_isolated("python-text", ConversionRequest(tmp_path / "in.txt", tmp_path / "out.md"), timeout_seconds=value)


@pytest.mark.parametrize("value", [True, 0, -1, MAX_WORKER_MEMORY_BYTES + 1])
def test_native_worker_rejects_invalid_memory_limit(tmp_path, value):
    with pytest.raises(ValueError):
        run_engine_isolated("python-text", ConversionRequest(tmp_path / "in.txt", tmp_path / "out.md"), memory_limit_bytes=value)


def test_native_worker_preserves_existing_output_on_failure(tmp_path):
    source = tmp_path / "source.txt"
    output = tmp_path / "result.md"
    source.write_text("safe source", encoding="utf-8")
    output.write_text("do not overwrite", encoding="utf-8")
    with pytest.raises(ConversionError):
        run_engine_isolated("python-text", ConversionRequest(source, output), timeout_seconds=30)
    assert output.read_text(encoding="utf-8") == "do not overwrite"


def _wait_in_child(ready):
    import os
    import time
    if os.name != "nt":
        os.setsid()
    ready.set()
    time.sleep(60)


def test_worker_termination_kills_the_child_process_tree():
    import multiprocessing
    import time
    from app.workers.native_engine import _terminate_process_tree

    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    process = context.Process(target=_wait_in_child, args=(ready,), daemon=False)
    process.start()
    try:
        assert ready.wait(10), "child did not enter its isolated process session"
        _terminate_process_tree(process, None)
        process.join(5)
        assert not process.is_alive()
    finally:
        if process.is_alive():
            process.terminate()
            process.join(5)



class _FakeQueue:
    def close(self):
        pass

    def join_thread(self):
        pass


class _FakeProcess:
    pid = 987654321

    def __init__(self, *args, **kwargs):
        self.alive = False

    def start(self):
        self.alive = True

    def is_alive(self):
        return self.alive

    def terminate(self):
        self.alive = False

    def join(self, timeout=None):
        pass


class _FakeJob:
    def __init__(self, process, memory_limit_bytes):
        self.process = process

    def terminate(self):
        self.process.terminate()

    def close(self):
        pass


class _FakeContext:
    def Queue(self, maxsize=1):
        return _FakeQueue()

    def Event(self):
        class Event:
            def set(self):
                pass
        return Event()

    def Process(self, *args, **kwargs):
        self.process = _FakeProcess()
        return self.process


def test_native_worker_wall_timeout_terminates_process(monkeypatch, tmp_path):
    import app.workers.native_engine as worker

    context = _FakeContext()
    monkeypatch.setattr(worker.multiprocessing, "get_context", lambda method: context)
    monkeypatch.setattr(worker, "_WindowsWorkerJob", _FakeJob)
    if os.name != "nt":
        monkeypatch.setattr(worker.os, "killpg", lambda *args: (_ for _ in ()).throw(ProcessLookupError()))
    ticks = iter((10.0, 12.0))
    monkeypatch.setattr(worker.time, "monotonic", lambda: next(ticks, 12.0))

    with pytest.raises(ConversionError, match="exceeded 1 seconds"):
        run_engine_isolated(
            "python-text",
            ConversionRequest(tmp_path / "source.txt", tmp_path / "output.md"),
            timeout_seconds=1,
        )

    assert not context.process.is_alive()


def test_native_worker_cancellation_terminates_process(monkeypatch, tmp_path):
    import app.workers.native_engine as worker

    context = _FakeContext()
    monkeypatch.setattr(worker.multiprocessing, "get_context", lambda method: context)
    monkeypatch.setattr(worker, "_WindowsWorkerJob", _FakeJob)
    if os.name != "nt":
        monkeypatch.setattr(worker.os, "killpg", lambda *args: (_ for _ in ()).throw(ProcessLookupError()))

    def cancel():
        raise RuntimeError("cancel requested")

    with pytest.raises(RuntimeError, match="cancel requested"):
        run_engine_isolated(
            "python-text",
            ConversionRequest(tmp_path / "source.txt", tmp_path / "output.md"),
            cancellation_check=cancel,
        )

    assert not context.process.is_alive()



@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group termination semantics")
def test_worker_hard_kills_remaining_process_group_after_parent_exits(monkeypatch):
    import signal
    import app.workers.native_engine as worker

    class ExitedLeader:
        pid = 987654322

        def join(self, timeout=None):
            pass

        def is_alive(self):
            return False

    signals = []
    def record_killpg(pid, sig):
        signals.append((pid, sig))

    monkeypatch.setattr(worker.os, "killpg", record_killpg)
    worker._terminate_process_tree(ExitedLeader(), None)

    assert signals == [
        (987654322, signal.SIGTERM),
        (987654322, signal.SIGKILL),
    ]



def test_native_worker_start_failure_does_not_mask_original_error(monkeypatch, tmp_path):
    import app.workers.native_engine as worker

    class StartFailureProcess(_FakeProcess):
        def start(self):
            raise OSError("controlled process-start failure")

    class StartFailureContext(_FakeContext):
        def Process(self, *args, **kwargs):
            self.process = StartFailureProcess()
            return self.process

    context = StartFailureContext()
    monkeypatch.setattr(worker.multiprocessing, "get_context", lambda method: context)

    with pytest.raises(OSError, match="controlled process-start failure"):
        run_engine_isolated(
            "python-text",
            ConversionRequest(tmp_path / "source.txt", tmp_path / "output.md"),
        )
