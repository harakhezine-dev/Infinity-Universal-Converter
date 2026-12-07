"""Tests for job lifecycle management."""

from pathlib import Path

import pytest

from app.jobs.repository import InMemoryJobRepository
from app.models.contracts import ConversionJob

from app.jobs import (
    CancellationToken,
    InvalidJobTransitionError,
    JobCancelledError,
    JobError,
    JobManager,
    JobNotFoundError,
    JobStateMachine,
)
from app.models.contracts import (
    ConversionProgress,
    JobStatus,
)


def create_manager(tmp_path: Path) -> tuple[JobManager, str]:
    manager = JobManager()
    job = manager.create_job(
        tmp_path / "input.pdf",
        tmp_path / "output.png",
    )
    return manager, job.job_id


def test_create_job_starts_pending(tmp_path):
    manager, job_id = create_manager(tmp_path)

    job = manager.get_job(job_id)

    assert job.status is JobStatus.PENDING
    assert job.progress.percentage == 0


def test_create_job_generates_unique_ids(tmp_path):
    manager = JobManager()

    first = manager.create_job(
        tmp_path / "a.pdf",
        tmp_path / "a.png",
    )
    second = manager.create_job(
        tmp_path / "b.pdf",
        tmp_path / "b.png",
    )

    assert first.job_id != second.job_id


def test_list_jobs_returns_all_jobs(tmp_path):
    manager = JobManager()
    manager.create_job(tmp_path / "a.pdf", tmp_path / "a.png")
    manager.create_job(tmp_path / "b.pdf", tmp_path / "b.png")

    assert len(manager.list_jobs()) == 2


def test_start_job_changes_status_and_timestamp(tmp_path):
    manager, job_id = create_manager(tmp_path)

    job = manager.start_job(job_id)

    assert job.status is JobStatus.RUNNING
    assert job.started_at is not None


def test_complete_job_sets_terminal_state(tmp_path):
    manager, job_id = create_manager(tmp_path)
    manager.start_job(job_id)

    job = manager.complete_job(job_id)

    assert job.status is JobStatus.COMPLETED
    assert job.progress.percentage == 100
    assert job.finished_at is not None


def test_fail_job_stores_error(tmp_path):
    manager, job_id = create_manager(tmp_path)
    manager.start_job(job_id)

    job = manager.fail_job(job_id, "Conversion failed")

    assert job.status is JobStatus.FAILED
    assert job.error_message == "Conversion failed"
    assert job.finished_at is not None


def test_fail_job_rejects_empty_error(tmp_path):
    manager, job_id = create_manager(tmp_path)
    manager.start_job(job_id)

    with pytest.raises(ValueError):
        manager.fail_job(job_id, "  ")


def test_cancel_pending_job(tmp_path):
    manager, job_id = create_manager(tmp_path)

    job = manager.cancel_job(job_id)

    assert job.status is JobStatus.CANCELLED
    assert job.finished_at is not None
    assert manager.get_cancellation_token(job_id).is_cancelled


def test_cancel_running_job(tmp_path):
    manager, job_id = create_manager(tmp_path)
    manager.start_job(job_id)

    job = manager.cancel_job(job_id)

    assert job.status is JobStatus.CANCELLED
    assert manager.get_cancellation_token(job_id).is_cancelled


def test_cancel_after_commit_started_does_not_mark_published_job_cancelled(tmp_path):
    manager, job_id = create_manager(tmp_path)
    manager.start_job(job_id)
    token = manager.get_cancellation_token(job_id)

    token.begin_commit()

    job = manager.cancel_job(job_id)

    assert token.is_committing
    assert not token.is_cancelled
    assert job.status is JobStatus.RUNNING
    assert manager.complete_job(job_id).status is JobStatus.COMPLETED


def test_commit_barrier_rejects_a_prior_cancellation(tmp_path):
    from app.jobs import JobCancelledError

    manager, job_id = create_manager(tmp_path)
    manager.start_job(job_id)
    token = manager.get_cancellation_token(job_id)
    manager.cancel_job(job_id)

    with pytest.raises(JobCancelledError):
        token.begin_commit()


def test_progress_can_be_updated(tmp_path):
    manager, job_id = create_manager(tmp_path)
    manager.start_job(job_id)

    job = manager.update_progress(
        job_id,
        ConversionProgress(
            percentage=45,
            message="Processing",
        ),
    )

    assert job.progress.percentage == 45
    assert job.progress.message == "Processing"


def test_progress_cannot_decrease(tmp_path):
    manager, job_id = create_manager(tmp_path)
    manager.start_job(job_id)
    manager.update_progress(job_id, ConversionProgress(60))

    with pytest.raises(JobError):
        manager.update_progress(job_id, ConversionProgress(40))


def test_progress_cannot_reach_100_directly(tmp_path):
    manager, job_id = create_manager(tmp_path)
    manager.start_job(job_id)

    with pytest.raises(JobError):
        manager.update_progress(job_id, ConversionProgress(100))


def test_progress_requires_running_job(tmp_path):
    manager, job_id = create_manager(tmp_path)

    with pytest.raises(JobError):
        manager.update_progress(job_id, ConversionProgress(20))


def test_terminal_job_cannot_be_restarted(tmp_path):
    manager, job_id = create_manager(tmp_path)
    manager.start_job(job_id)
    manager.complete_job(job_id)

    with pytest.raises(InvalidJobTransitionError):
        manager.start_job(job_id)


def test_terminal_job_cannot_be_cancelled_again(tmp_path):
    manager, job_id = create_manager(tmp_path)
    manager.cancel_job(job_id)

    with pytest.raises(InvalidJobTransitionError):
        manager.cancel_job(job_id)


def test_unknown_job_raises_not_found():
    manager = JobManager()

    with pytest.raises(JobNotFoundError):
        manager.get_job("missing-job")


def test_state_machine_rejects_terminal_transition():
    assert not JobStateMachine.can_transition(
        JobStatus.COMPLETED,
        JobStatus.RUNNING,
    )


def test_cancellation_token_is_thread_safe_signal():
    token = CancellationToken()

    assert not token.is_cancelled
    token.request_cancel()

    assert token.is_cancelled
    assert token.wait(timeout=0)


def test_cancellation_token_raises_when_requested():
    token = CancellationToken()
    token.request_cancel()

    with pytest.raises(JobCancelledError):
        token.raise_if_cancelled()


def test_job_options_are_preserved(tmp_path):
    manager = JobManager()
    job = manager.create_job(
        tmp_path / "input.pdf",
        tmp_path / "output.png",
        options={"quality": 90},
    )

    assert job.options["quality"] == 90


def test_injected_repository_job_gets_cancellation_token(tmp_path):
    repository = InMemoryJobRepository()
    existing_job = ConversionJob(
        input_path=tmp_path / "existing.pdf",
        output_path=tmp_path / "existing.png",
    )
    repository.add(existing_job)

    manager = JobManager(repository=repository)

    token = manager.get_cancellation_token(existing_job.job_id)

    assert not token.is_cancelled


def test_injected_repository_job_can_be_cancelled(tmp_path):
    repository = InMemoryJobRepository()
    existing_job = ConversionJob(
        input_path=tmp_path / "existing.pdf",
        output_path=tmp_path / "existing.png",
    )
    repository.add(existing_job)

    manager = JobManager(repository=repository)
    cancelled_job = manager.cancel_job(existing_job.job_id)

    assert cancelled_job.status is JobStatus.CANCELLED
    assert manager.get_cancellation_token(existing_job.job_id).is_cancelled



def test_job_manager_preserves_additional_input_paths(tmp_path):
    manager = JobManager()
    job = manager.create_job(
        tmp_path / "first.pdf",
        tmp_path / "merged.pdf",
        options={"operation": "merge"},
        additional_input_paths=(tmp_path / "second.pdf",),
    )

    assert job.additional_input_paths == (tmp_path / "second.pdf",)
    assert job.options["operation"] == "merge"



def test_delete_terminal_job_removes_only_finished_history(tmp_path):
    manager = JobManager()
    job = manager.create_job(tmp_path / "input.pdf", tmp_path / "output.png")
    manager.start_job(job.job_id)
    manager.complete_job(job.job_id)

    manager.delete_terminal_job(job.job_id)

    assert manager.list_jobs() == ()
    with pytest.raises(JobNotFoundError):
        manager.get_job(job.job_id)


def test_delete_terminal_job_rejects_active_jobs(tmp_path):
    manager, job_id = create_manager(tmp_path)

    with pytest.raises(JobError, match="Active job history cannot be deleted"):
        manager.delete_terminal_job(job_id)

    assert manager.get_job(job_id).status is JobStatus.PENDING


def test_delete_terminal_job_rejects_running_jobs(tmp_path):
    manager, job_id = create_manager(tmp_path)
    manager.start_job(job_id)

    with pytest.raises(JobError, match="Active job history cannot be deleted"):
        manager.delete_terminal_job(job_id)

    assert manager.get_job(job_id).status is JobStatus.RUNNING
