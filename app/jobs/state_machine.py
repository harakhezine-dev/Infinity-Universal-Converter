"""Validation of conversion job state transitions."""

from app.jobs.errors import InvalidJobTransitionError
from app.models.contracts import JobStatus


class JobStateMachine:
    """Defines the permitted lifecycle transitions."""

    _TRANSITIONS = {
        JobStatus.PENDING: frozenset({
            JobStatus.RUNNING,
            JobStatus.CANCELLED,
        }),
        JobStatus.RUNNING: frozenset({
            JobStatus.COMPLETED,
            JobStatus.FAILED,
            JobStatus.CANCELLED,
        }),
        JobStatus.COMPLETED: frozenset(),
        JobStatus.FAILED: frozenset(),
        JobStatus.CANCELLED: frozenset(),
    }

    @classmethod
    def can_transition(
        cls,
        current: JobStatus,
        target: JobStatus,
    ) -> bool:
        return target in cls._TRANSITIONS[current]

    @classmethod
    def validate_transition(
        cls,
        current: JobStatus,
        target: JobStatus,
    ) -> None:
        if not cls.can_transition(current, target):
            raise InvalidJobTransitionError(
                f"Invalid job transition: {current.value} -> {target.value}"
            )
