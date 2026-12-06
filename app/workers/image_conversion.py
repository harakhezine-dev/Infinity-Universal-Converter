"""Sequential background worker for image conversion batches."""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping, Sequence

from PySide6.QtCore import QObject, QRunnable, Signal

from app.jobs import JobManager, JobCancelledError
from app.models.contracts import ConversionJob, JobStatus
from app.services.conversion_service import ConversionService
from app.engines.base import ConversionRequest


class ImageWorkerSignals(QObject):
    """Thread-safe signals delivered to the GUI thread by Qt."""

    job_started = Signal(str)
    job_succeeded = Signal(str, str)
    job_failed = Signal(str, str)
    job_cancelled = Signal(str)
    batch_progress = Signal(int, int)
    batch_finished = Signal()


class ImageConversionBatchWorker(QRunnable):
    """Execute queued image jobs sequentially outside the GUI thread."""

    def __init__(
        self,
        jobs: Sequence[ConversionJob],
        manager: JobManager,
        service: ConversionService,
        *,
        ephemeral_options: Mapping[str, Mapping[str, object]] | None = None,
    ) -> None:
        super().__init__()
        if not jobs:
            raise ValueError("At least one conversion job is required")
        self.jobs = tuple(jobs)
        self.manager = manager
        self.service = service
        self.signals = ImageWorkerSignals()
        self._ephemeral_options = {
            job_id: dict(options)
            for job_id, options in (ephemeral_options or {}).items()
        }
        # Take ownership of caller-provided mutable secrets immediately.
        # This prevents a second live password copy being retained by the UI.
        if isinstance(ephemeral_options, MutableMapping):
            for values in ephemeral_options.values():
                if isinstance(values, MutableMapping):
                    values.clear()
            ephemeral_options.clear()
        self.setAutoDelete(True)

    def _mark_cancelled(self, job_id: str) -> None:
        current = self.manager.get_job(job_id)
        if current.status in {JobStatus.PENDING, JobStatus.RUNNING}:
            self.manager.cancel_job(job_id)
        self.signals.job_cancelled.emit(job_id)

    def run(self) -> None:
        total = len(self.jobs)
        completed = 0
        try:
            for job in self.jobs:
                token = self.manager.get_cancellation_token(job.job_id)
                try:
                    token.raise_if_cancelled()
                    self.manager.start_job(job.job_id)
                    self.signals.job_started.emit(job.job_id)

                    # Sensitive per-run settings (such as PDF passwords) are
                    # merged only in memory and never copied into ConversionJob.
                    request_options = dict(job.options)
                    request_options.update(
                        self._ephemeral_options.get(job.job_id, {})
                    )
                    request = ConversionRequest(
                        input_path=job.input_path,
                        output_path=job.output_path,
                        overwrite=False,
                        options=request_options,
                        cancellation_check=token.raise_if_cancelled,
                        additional_input_paths=job.additional_input_paths,
                    )
                    request_options.clear()
                    result = self.service.convert(request)
                    # ConversionService checks cancellation immediately before
                    # publication. Once it returns, output is committed and the
                    # job must finish as completed rather than be retroactively
                    # marked cancelled by a late UI click.
                    self.manager.complete_job(job.job_id)
                    self.signals.job_succeeded.emit(
                        job.job_id, str(result.output_path)
                    )
                except Exception as exc:
                    if token.is_cancelled or isinstance(exc, JobCancelledError):
                        self._mark_cancelled(job.job_id)
                    else:
                        current = self.manager.get_job(job.job_id)
                        message = str(exc).strip() or "Image conversion failed"
                        if current.status is JobStatus.RUNNING:
                            self.manager.fail_job(job.job_id, message)
                        elif current.status is JobStatus.PENDING:
                            self.manager.start_job(job.job_id)
                            self.manager.fail_job(job.job_id, message)
                        self.signals.job_failed.emit(job.job_id, message)
                finally:
                    request = None
                    self._ephemeral_options.pop(job.job_id, None)
                    completed += 1
                    self.signals.batch_progress.emit(completed, total)
        finally:
            # Drop secrets for jobs cancelled before their turn as well.
            for values in self._ephemeral_options.values():
                values.clear()
            self._ephemeral_options.clear()
            self.signals.batch_finished.emit()
