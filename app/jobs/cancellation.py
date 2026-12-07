"""Thread-safe cooperative cancellation support."""

from __future__ import annotations

from threading import Event, Lock

from app.jobs.errors import JobCancelledError


class CancellationToken:
    """A thread-safe signal that a running job should stop."""

    def __init__(self) -> None:
        self._event = Event()
        self._lock = Lock()
        self._commit_started = False

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def request_cancel(self) -> bool:
        """Request cancellation unless output publication is irreversible.

        Cancellation is mutually exclusive with begin_commit(). Once the
        commit barrier is crossed, the worker must finish or fail; marking
        the job cancelled could misreport an output that was published.
        """
        with self._lock:
            if self._commit_started:
                return False
            self._event.set()
            return True

    def begin_commit(self) -> None:
        """Atomically enter the non-cancellable output-publication phase."""
        with self._lock:
            if self._event.is_set():
                raise JobCancelledError("Job cancellation requested before publication")
            self._commit_started = True

    @property
    def is_committing(self) -> bool:
        """Return whether the output-publication phase has started."""
        with self._lock:
            return self._commit_started

    def wait(self, timeout: float | None = None) -> bool:
        """Wait for cancellation; return True if cancellation was requested."""
        return self._event.wait(timeout)

    def raise_if_cancelled(self) -> None:
        """Raise when the operation should stop cooperatively."""
        if self.is_cancelled:
            raise JobCancelledError("Job cancellation requested")
