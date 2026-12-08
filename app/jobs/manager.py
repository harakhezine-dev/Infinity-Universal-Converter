"""Application service for conversion job lifecycle management."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any, Mapping

from app.jobs.cancellation import CancellationToken
from app.jobs.errors import JobError, JobNotFoundError
from app.jobs.repository import InMemoryJobRepository, JobRepository
from app.jobs.state_machine import JobStateMachine
from app.models.contracts import (
    ConversionJob,
    ConversionProgress,
    JobStatus,
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JobManager:
    """Create, track, update, and cancel conversion jobs.

    This component manages lifecycle state only. It does not execute
    conversion engines or create background workers.
    """

    def __init__(self, repository: JobRepository | None = None) -> None:
        self._repository = (
            repository if repository is not None else InMemoryJobRepository()
        )
        self._tokens: dict[str, CancellationToken] = {}
        self._lock = RLock()

    def create_job(
        self,
        input_path: Path | str,
        output_path: Path | str,
        options: Mapping[str, Any] | None = None,
        additional_input_paths: tuple[Path | str, ...] = (),
    ) -> ConversionJob:
        """Create and store a new pending job."""
        with self._lock:
            job = ConversionJob(
                input_path=Path(input_path),
                output_path=Path(output_path),
                options=options or {},
                additional_input_paths=additional_input_paths,
            )
            self._repository.add(job)
            self._tokens[job.job_id] = CancellationToken()
            return job

    def get_job(self, job_id: str) -> ConversionJob:
        with self._lock:
            return self._repository.get(job_id)

    def list_jobs(self) -> tuple[ConversionJob, ...]:
        with self._lock:
            return self._repository.list_all()

    def clear_terminal_history(self) -> int:
        """Delete completed/failed/cancelled records but preserve active jobs."""
        with self._lock:
            return self._repository.clear_terminal()

    def delete_terminal_job(self, job_id: str) -> None:
        """Delete a single completed/failed/cancelled job; preserve active work."""
        with self._lock:
            job = self._repository.get(job_id)
            if job.status not in {
                JobStatus.COMPLETED,
                JobStatus.FAILED,
                JobStatus.CANCELLED,
            }:
                raise JobError("Active job history cannot be deleted")
            if not self._repository.delete_terminal(job_id):
                raise JobError("Job history record is no longer terminal")
            self._tokens.pop(job_id, None)

    def set_history_limit(self, max_entries: int) -> None:
        """Set the maximum retained terminal history record count."""
        with self._lock:
            self._repository.set_retention_limit(max_entries)


    def set_history_retention_days(self, retention_days: int) -> None:
        """Set age-based retention for terminal history; zero disables it."""
        with self._lock:
            self._repository.set_retention_days(retention_days)

    def _get_or_create_token_locked(
        self,
        job_id: str,
    ) -> CancellationToken:
        token = self._tokens.get(job_id)
        if token is None:
            token = CancellationToken()
            self._tokens[job_id] = token
        return token

    def get_cancellation_token(self, job_id: str) -> CancellationToken:
        with self._lock:
            self._repository.get(job_id)
            return self._get_or_create_token_locked(job_id)

    def _transition(
        self,
        job: ConversionJob,
        target: JobStatus,
        **changes: Any,
    ) -> ConversionJob:
        JobStateMachine.validate_transition(job.status, target)
        updated = replace(job, status=target, **changes)
        self._repository.update(updated)
        return updated

    def start_job(self, job_id: str) -> ConversionJob:
        """Move a pending job to running."""
        with self._lock:
            job = self._repository.get(job_id)
            return self._transition(
                job,
                JobStatus.RUNNING,
                started_at=_utc_now(),
            )

    def update_progress(
        self,
        job_id: str,
        progress: ConversionProgress,
    ) -> ConversionJob:
        """Update progress for a running job."""
        if not isinstance(progress, ConversionProgress):
            raise ValueError("progress must be ConversionProgress")

        with self._lock:
            job = self._repository.get(job_id)

            if job.status is not JobStatus.RUNNING:
                raise JobError("Progress can only be updated for running jobs")

            if progress.percentage < job.progress.percentage:
                raise JobError("Progress percentage cannot decrease")

            if progress.percentage >= 100:
                raise JobError(
                    "Use complete_job() to complete a conversion job"
                )

            updated = replace(job, progress=progress)
            self._repository.update(updated)
            return updated

    def complete_job(self, job_id: str) -> ConversionJob:
        """Mark a running job as completed."""
        with self._lock:
            job = self._repository.get(job_id)
            return self._transition(
                job,
                JobStatus.COMPLETED,
                progress=ConversionProgress(
                    percentage=100,
                    message="Completed",
                ),
                finished_at=_utc_now(),
            )

    def fail_job(
        self,
        job_id: str,
        error_message: str,
    ) -> ConversionJob:
        """Mark a running job as failed."""
        if not isinstance(error_message, str) or not error_message.strip():
            raise ValueError("error_message cannot be empty")

        with self._lock:
            job = self._repository.get(job_id)
            return self._transition(
                job,
                JobStatus.FAILED,
                error_message=error_message.strip(),
                finished_at=_utc_now(),
            )

    def cancel_job(self, job_id: str) -> ConversionJob:
        """Request cancellation unless the worker has begun output publication.

        The cancellation token's commit barrier is checked while holding the
        manager lock. If publication has already become irreversible, return
        the current running job unchanged so the worker can record its real
        terminal result instead of reporting a cancelled job with an output.
        """
        with self._lock:
            job = self._repository.get(job_id)
            if job.status not in {JobStatus.PENDING, JobStatus.RUNNING}:
                JobStateMachine.validate_transition(job.status, JobStatus.CANCELLED)

            token = self._get_or_create_token_locked(job_id)
            if not token.request_cancel():
                return job

            return self._transition(
                job,
                JobStatus.CANCELLED,
                finished_at=_utc_now(),
            )
