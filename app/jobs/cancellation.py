"""Thread-safe cooperative cancellation support."""

from __future__ import annotations

from threading import Event

from app.jobs.errors import JobCancelledError


class CancellationToken:
    """A thread-safe signal that a running job should stop."""

    def __init__(self) -> None:
        self._event = Event()

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def request_cancel(self) -> None:
        """Signal cancellation. Safe to call from another thread."""
        self._event.set()

    def wait(self, timeout: float | None = None) -> bool:
        """Wait for cancellation; return True if cancellation was requested."""
        return self._event.wait(timeout)

    def raise_if_cancelled(self) -> None:
        """Raise when the operation should stop cooperatively."""
        if self.is_cancelled:
            raise JobCancelledError("Job cancellation requested")
