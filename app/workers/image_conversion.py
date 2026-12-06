"""Sequential background worker for image conversion batches."""

from __future__ import annotations

from collections.abc import Sequence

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
    ) -> None:
        super().__init__()
        if not jobs:
            raise ValueError("At least one conversion job is required")
        self.jobs = tuple(jobs)
        self.manager = manager
        self.service = service
        self.signals = ImageWorkerSignals()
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

                    request = ConversionRequest(
                        input_path=job.input_path,
                        output_path=job.output_path,
                        overwrite=False,
                        options=job.options,
                        cancellation_check=token.raise_if_cancelled,
                        additional_input_paths=job.additional_input_paths,
                    )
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
                    completed += 1
                    self.signals.batch_progress.emit(completed, total)
        finally:
            self.signals.batch_finished.emit()
