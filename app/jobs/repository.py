"""Job repository contracts and an in-memory implementation."""

from __future__ import annotations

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


class InMemoryJobRepository:
    """Thread-safe repository for the current application process."""

    def __init__(self) -> None:
        self._jobs: dict[str, ConversionJob] = {}
        self._lock = RLock()

    def add(self, job: ConversionJob) -> None:
        with self._lock:
            if job.job_id in self._jobs:
                raise DuplicateJobError(
                    f"Job already exists: {job.job_id}"
                )
            self._jobs[job.job_id] = job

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

    def list_all(self) -> tuple[ConversionJob, ...]:
        with self._lock:
            return tuple(self._jobs.values())
