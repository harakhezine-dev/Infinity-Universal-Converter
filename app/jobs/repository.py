"""Job repository contracts and an in-memory implementation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from threading import RLock
from typing import Protocol

from app.jobs.errors import DuplicateJobError, JobNotFoundError
from app.models.contracts import ConversionJob


class JobRepository(Protocol):
    """Storage interface for conversion job snapshots."""

    def add(self, job: ConversionJob) -> None:
        ...

    def get(self, job_id: str) -> ConversionJob:
        ...

    def update(self, job: ConversionJob) -> None:
        ...

    def list_all(self) -> tuple[ConversionJob, ...]:
        ...

    def clear_terminal(self) -> int:
        ...

    def delete_terminal(self, job_id: str) -> bool:
        ...


    def set_retention_limit(self, max_entries: int) -> None:
        ...

    def set_retention_days(self, retention_days: int) -> None:
        ...


class InMemoryJobRepository:
    """Thread-safe repository for the current application process."""

    def __init__(
        self,
        *,
        max_history_entries: int = 2000,
        history_retention_days: int = 0,
    ) -> None:
        if (
            isinstance(max_history_entries, bool)
            or not isinstance(max_history_entries, int)
            or max_history_entries < 1
        ):
            raise ValueError("max_history_entries must be a positive integer")
        if (
            isinstance(history_retention_days, bool)
            or not isinstance(history_retention_days, int)
            or not 0 <= history_retention_days <= 3650
        ):
            raise ValueError("history_retention_days must be between 0 and 3650")
        self._jobs: dict[str, ConversionJob] = {}
        self._max_history_entries = max_history_entries
        self._history_retention_days = history_retention_days
        self._lock = RLock()

    def _prune_locked(self) -> None:
        terminal_ids = [
            job_id
            for job_id, job in self._jobs.items()
            if job.status.value in {"completed", "failed", "cancelled"}
        ]
        if self._history_retention_days:
            cutoff = datetime.now(timezone.utc) - timedelta(
                days=self._history_retention_days
            )
            expired_ids = {
                job_id
                for job_id in terminal_ids
                if (self._jobs[job_id].finished_at or self._jobs[job_id].created_at) < cutoff
            }
            for job_id in expired_ids:
                self._jobs.pop(job_id, None)
        terminal = [
            job
            for job in self._jobs.values()
            if job.status.value in {"completed", "failed", "cancelled"}
        ]
        terminal.sort(
            key=lambda job: (job.created_at, job.job_id),
            reverse=True,
        )
        for job in terminal[self._max_history_entries:]:
            self._jobs.pop(job.job_id, None)

    def add(self, job: ConversionJob) -> None:
        with self._lock:
            if job.job_id in self._jobs:
                raise DuplicateJobError(
                    f"Job already exists: {job.job_id}"
                )
            self._jobs[job.job_id] = job
            self._prune_locked()

    def get(self, job_id: str) -> ConversionJob:
        with self._lock:
            try:
                return self._jobs[job_id]
            except KeyError as exc:
                raise JobNotFoundError(
                    f"Job not found: {job_id}"
                ) from exc

    def update(self, job: ConversionJob) -> None:
        with self._lock:
            if job.job_id not in self._jobs:
                raise JobNotFoundError(
                    f"Job not found: {job.job_id}"
                )
            self._jobs[job.job_id] = job
            self._prune_locked()

    def list_all(self) -> tuple[ConversionJob, ...]:
        with self._lock:
            return tuple(
                sorted(
                    self._jobs.values(),
                    key=lambda job: (job.created_at, job.job_id),
                    reverse=True,
                )
            )


    def clear_terminal(self) -> int:
        """Delete completed, failed, and cancelled history records."""
        with self._lock:
            terminal_ids = [
                job_id
                for job_id, job in self._jobs.items()
                if job.status.value in {"completed", "failed", "cancelled"}
            ]
            for job_id in terminal_ids:
                self._jobs.pop(job_id, None)
            return len(terminal_ids)

    def delete_terminal(self, job_id: str) -> bool:
        """Delete one terminal record; active and unknown records are preserved."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.status.value not in {
                "completed", "failed", "cancelled"
            }:
                return False
            del self._jobs[job_id]
            return True

    def set_retention_limit(self, max_entries: int) -> None:
        """Keep at most max_entries terminal records, preserving active jobs."""
        if (
            isinstance(max_entries, bool)
            or not isinstance(max_entries, int)
            or max_entries < 1
        ):
            raise ValueError("max_entries must be a positive integer")
        with self._lock:
            self._max_history_entries = max_entries
            self._prune_locked()

    def set_retention_days(self, retention_days: int) -> None:
        """Set age retention for terminal records; zero disables age-based pruning."""
        if (
            isinstance(retention_days, bool)
            or not isinstance(retention_days, int)
            or not 0 <= retention_days <= 3650
        ):
            raise ValueError("retention_days must be between 0 and 3650")
        with self._lock:
            self._history_retention_days = retention_days
            self._prune_locked()

