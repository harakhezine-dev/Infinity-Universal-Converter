"""Tests for the threaded image conversion batch worker."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from app.core.errors import ConversionError
from app.jobs import JobManager
from app.models.contracts import JobStatus
from app.workers.image_conversion import ImageConversionBatchWorker


class FakeConversionService:
    def __init__(self, *, fail: bool = False, cancel_before_write=None):
        self.fail = fail
        self.cancel_before_write = cancel_before_write
        self.calls = []

    def convert(self, request):
        self.calls.append(request)
        if self.cancel_before_write is not None:
            self.cancel_before_write()
        if request.cancellation_check is not None:
            request.cancellation_check()
        if self.fail:
            raise ConversionError("controlled conversion failure")
        if request.commit_start is not None:
            request.commit_start()
        request.output_path.parent.mkdir(parents=True, exist_ok=True)
        request.output_path.write_bytes(b"converted")
        if request.cancellation_check is not None:
            request.cancellation_check()
        return type(
            "Result",
            (),
            {"output_path": request.output_path},
        )()


def make_jobs(tmp_path, count=2):
    manager = JobManager()
    jobs = tuple(
        manager.create_job(
            tmp_path / f"source-{index}.png",
            tmp_path / f"output-{index}.jpg",
        )
        for index in range(count)
    )
    return manager, jobs


def test_worker_completes_batch_and_emits_output_paths(tmp_path):
    manager, jobs = make_jobs(tmp_path)
    service = FakeConversionService()
    worker = ImageConversionBatchWorker(jobs, manager, service)
    successes = []
    progress = []
    finished = []
    worker.signals.job_succeeded.connect(
        lambda job_id, output: successes.append((job_id, output))
    )
    worker.signals.batch_progress.connect(
        lambda completed, total: progress.append((completed, total))
    )
    worker.signals.batch_finished.connect(lambda: finished.append(True))

    worker.run()

    assert [manager.get_job(job.job_id).status for job in jobs] == [
        JobStatus.COMPLETED,
        JobStatus.COMPLETED,
    ]
    assert len(successes) == 2
    assert progress == [(1, 2), (2, 2)]
    assert finished == [True]
    assert all(job.output_path.read_bytes() == b"converted" for job in jobs)


def test_worker_marks_conversion_errors_as_failed_and_continues(tmp_path):
    manager, jobs = make_jobs(tmp_path)
    service = FakeConversionService(fail=True)
    worker = ImageConversionBatchWorker(jobs, manager, service)
    failures = []
    worker.signals.job_failed.connect(
        lambda job_id, message: failures.append((job_id, message))
    )

    worker.run()

    assert all(
        manager.get_job(job.job_id).status is JobStatus.FAILED
        for job in jobs
    )
    assert len(failures) == 2


def test_worker_cancels_pending_job_before_start(tmp_path):
    manager, jobs = make_jobs(tmp_path, count=1)
    manager.get_cancellation_token(jobs[0].job_id).request_cancel()
    service = FakeConversionService()
    worker = ImageConversionBatchWorker(jobs, manager, service)
    cancelled = []
    worker.signals.job_cancelled.connect(cancelled.append)

    worker.run()

    assert manager.get_job(jobs[0].job_id).status is JobStatus.CANCELLED
    assert service.calls == []
    assert cancelled == [jobs[0].job_id]


def test_worker_stops_before_publish_when_cancelled_during_conversion(tmp_path):
    manager, jobs = make_jobs(tmp_path, count=1)
    token = manager.get_cancellation_token(jobs[0].job_id)
    service = FakeConversionService(
        cancel_before_write=token.request_cancel
    )
    worker = ImageConversionBatchWorker(jobs, manager, service)

    worker.run()

    assert manager.get_job(jobs[0].job_id).status is JobStatus.CANCELLED
    assert not jobs[0].output_path.exists()


def test_worker_rejects_empty_batch():
    manager = JobManager()
    with pytest.raises(ValueError, match="At least one"):
        ImageConversionBatchWorker([], manager, FakeConversionService())



def test_worker_keeps_completed_result_when_cancel_arrives_after_publish(tmp_path):
    manager, jobs = make_jobs(tmp_path, count=1)
    token = manager.get_cancellation_token(jobs[0].job_id)

    class LateCancelService:
        def convert(self, request):
            request.commit_start()
            request.output_path.parent.mkdir(parents=True, exist_ok=True)
            request.output_path.write_bytes(b"published")
            # Simulate a UI cancel after the service has crossed its
            # irreversible publication barrier but before the worker records
            # completion. The manager must leave the running job untouched.
            late_cancelled_job = manager.cancel_job(jobs[0].job_id)
            assert late_cancelled_job.status is JobStatus.RUNNING
            assert not token.is_cancelled
            return type(
                "Result",
                (),
                {"output_path": request.output_path},
            )()

    worker = ImageConversionBatchWorker(
        jobs, manager, LateCancelService()
    )
    worker.run()

    assert manager.get_job(jobs[0].job_id).status is JobStatus.COMPLETED
    assert jobs[0].output_path.read_bytes() == b"published"



def test_worker_uses_ephemeral_options_without_persisting_them(tmp_path):
    manager, jobs = make_jobs(tmp_path, count=1)
    secret_options = {jobs[0].job_id: {"password": "sensitive-pdf-password"}}
    captured = []

    class CapturingService:
        def convert(self, request):
            captured.append(dict(request.options))
            request.output_path.parent.mkdir(parents=True, exist_ok=True)
            request.output_path.write_bytes(b"ok")
            return type("Result", (), {"output_path": request.output_path})()

    worker = ImageConversionBatchWorker(
        jobs,
        manager,
        CapturingService(),
        ephemeral_options=secret_options,
    )
    worker.run()

    assert captured == [{"password": "sensitive-pdf-password"}]
    assert "password" not in manager.get_job(jobs[0].job_id).options
    assert secret_options == {}
    assert worker._ephemeral_options == {}
