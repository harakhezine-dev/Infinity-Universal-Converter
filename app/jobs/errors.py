"""Errors raised by the job management subsystem."""

from app.core.errors import ApplicationError


class JobError(ApplicationError):
    """Base class for job management errors."""


class JobNotFoundError(JobError):
    """Raised when a job does not exist."""


class InvalidJobTransitionError(JobError):
    """Raised when a job state transition is not permitted."""


class DuplicateJobError(JobError):
    """Raised when a job ID already exists."""


class JobCancelledError(JobError):
    """Raised when a cooperative cancellation is observed."""
