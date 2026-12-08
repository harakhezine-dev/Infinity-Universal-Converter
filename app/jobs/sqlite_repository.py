"""Persistent, privacy-aware SQLite storage for conversion job history."""
from __future__ import annotations

import json
import os
import sqlite3
import stat
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from typing import Iterator

from app.jobs.errors import DuplicateJobError, JobNotFoundError, JobError
from app.models.contracts import (
    ConversionJob,
    ConversionProgress,
    JobStatus,
)

_SCHEMA_VERSION = 1
_APPLICATION_ID = 0x49494331  # "IIC1"
_DEFAULT_MAX_HISTORY_ENTRIES = 2000
_MAX_HISTORY_ERROR_CHARS = 2000


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _serialize_datetime(value: datetime | None) -> str | None:
    return (
        value.astimezone(timezone.utc).isoformat()
        if value is not None
        else None
    )


def _deserialize_datetime(value: str | None) -> datetime | None:
    if value is None:
        return None
    result = datetime.fromisoformat(value)
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("Stored job timestamp is not timezone-aware")
    return result


class SQLiteJobRepository:
    """Store job metadata locally without persisting conversion options.

    Input/output paths and status metadata are saved for history. The
    ConversionJob.options mapping is intentionally never serialized because
    it can contain one-run secrets such as PDF passwords or private settings.
    No document contents or OCR text are stored.
    """

    def __init__(
        self,
        path: Path | str,
        *,
        max_history_entries: int = _DEFAULT_MAX_HISTORY_ENTRIES,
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

        self.path = Path(path).expanduser()
        self.max_history_entries = max_history_entries
        self.history_retention_days = history_retention_days
        self._lock = RLock()
        self._parent_identity: tuple[int, int] | None = None
        self._database_identity: tuple[int, int] | None = None

        self._prepare_database()
        self._initialize_schema()
        self._recover_interrupted_jobs()
        self._prune_history()

    @staticmethod
    def _identity(info: os.stat_result) -> tuple[int, int]:
        return int(info.st_dev), int(info.st_ino)

    @staticmethod
    def _is_reparse(info: os.stat_result) -> bool:
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        return bool(getattr(info, "st_file_attributes", 0) & reparse_flag)

    @classmethod
    def _assert_directory(cls, path: Path) -> os.stat_result:
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or cls._is_reparse(info):
            raise JobError("Job history parent must be a real, non-reparse directory")
        if not info.st_ino:
            raise JobError("Job history directory identity is unavailable")
        if os.name != "nt" and hasattr(os, "getuid") and info.st_uid != os.getuid():
            raise JobError("Job history directory is not owned by the current user")
        return info

    @classmethod
    def _assert_database_file(cls, path: Path) -> os.stat_result:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or cls._is_reparse(info):
            raise JobError("Job history database must be a regular non-reparse file")
        if not info.st_ino:
            raise JobError("Job history database identity is unavailable")
        if os.name != "nt" and hasattr(os, "getuid") and info.st_uid != os.getuid():
            raise JobError("Job history database is not owned by the current user")
        return info

    def _prepare_database(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            parent_info = self._assert_directory(self.path.parent)
            self._parent_identity = self._identity(parent_info)

            try:
                descriptor = os.open(
                    self.path,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY
                    | getattr(os, "O_NOFOLLOW", 0)
                    | getattr(os, "O_BINARY", 0),
                    0o600,
                )
            except FileExistsError:
                pass
            else:
                os.close(descriptor)

            database_info = self._assert_database_file(self.path)
            self._database_identity = self._identity(database_info)
            if os.name != "nt":
                os.chmod(self.path, 0o600)

            parent_after = self._assert_directory(self.path.parent)
            if self._identity(parent_after) != self._parent_identity:
                raise JobError("Job history directory changed during initialization")
            database_after = self._assert_database_file(self.path)
            if self._identity(database_after) != self._database_identity:
                raise JobError("Job history database changed during initialization")
        except JobError:
            raise
        except (OSError, RuntimeError, ValueError) as exc:
            raise JobError(f"Could not prepare job history database: {self.path}") from exc

    def _verify_database_path(self) -> None:
        parent_info = self._assert_directory(self.path.parent)
        database_info = self._assert_database_file(self.path)
        if self._identity(parent_info) != self._parent_identity:
            raise JobError("Job history directory identity changed")
        if self._identity(database_info) != self._database_identity:
            raise JobError("Job history database identity changed")

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection: sqlite3.Connection | None = None
        with self._lock:
            try:
                self._verify_database_path()
                connection = sqlite3.connect(
                    self.path,
                    timeout=10.0,
                    isolation_level=None,
                )
                connection.row_factory = sqlite3.Row
                connection.execute("PRAGMA busy_timeout = 10000")
                connection.execute("PRAGMA foreign_keys = ON")
                connection.execute("PRAGMA trusted_schema = OFF")
                # sqlite3 opens the file by path; re-check identity immediately
                # after opening so an unexpected path replacement fails closed.
                self._verify_database_path()
                yield connection
                self._verify_database_path()
            except JobError:
                raise
            except sqlite3.Error as exc:
                raise JobError("Job history database operation failed") from exc
            except (OSError, RuntimeError, ValueError) as exc:
                raise JobError("Job history database path is unsafe or unavailable") from exc
            finally:
                if connection is not None:
                    connection.close()

    @staticmethod
    def _begin(connection: sqlite3.Connection) -> None:
        connection.execute("BEGIN IMMEDIATE")

    @staticmethod
    def _commit(connection: sqlite3.Connection) -> None:
        connection.commit()

    @staticmethod
    def _rollback(connection: sqlite3.Connection) -> None:
        try:
            connection.rollback()
        except sqlite3.Error:
            pass

    def _initialize_schema(self) -> None:
        with self._connection() as connection:
            self._begin(connection)
            try:
                application_id = int(
                    connection.execute("PRAGMA application_id").fetchone()[0]
                )
                schema_version = int(
                    connection.execute("PRAGMA user_version").fetchone()[0]
                )
                if application_id not in (0, _APPLICATION_ID):
                    raise JobError("Job history database belongs to another application")
                if schema_version not in (0, _SCHEMA_VERSION):
                    raise JobError(
                        f"Unsupported job history schema version: {schema_version}"
                    )

                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS job_history (
                        job_id TEXT PRIMARY KEY,
                        input_path TEXT NOT NULL,
                        output_path TEXT NOT NULL,
                        additional_input_paths TEXT NOT NULL,
                        status TEXT NOT NULL CHECK (
                            status IN ('pending', 'running', 'completed', 'failed', 'cancelled')
                        ),
                        progress_percentage REAL NOT NULL,
                        progress_message TEXT NOT NULL,
                        progress_completed_units INTEGER,
                        progress_total_units INTEGER,
                        created_at TEXT NOT NULL,
                        started_at TEXT,
                        finished_at TEXT,
                        error_message TEXT
                    ) WITHOUT ROWID
                    """
                )
                connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_job_history_created_at
                    ON job_history(created_at DESC)
                    """
                )
                connection.execute(f"PRAGMA application_id = {_APPLICATION_ID}")
                connection.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")
                self._commit(connection)
            except Exception:
                self._rollback(connection)
                raise

        if os.name != "nt":
            try:
                os.chmod(self.path, 0o600)
                for suffix in ("-wal", "-shm"):
                    sidecar = Path(f"{self.path}{suffix}")
                    if sidecar.exists() and not sidecar.is_symlink():
                        os.chmod(sidecar, 0o600)
            except OSError as exc:
                raise JobError("Could not protect job history database permissions") from exc

    def _recover_interrupted_jobs(self) -> None:
        now = _serialize_datetime(_utc_now())
        with self._connection() as connection:
            self._begin(connection)
            try:
                connection.execute(
                    """
                    UPDATE job_history
                    SET status = 'failed',
                        error_message = ?,
                        finished_at = ?
                    WHERE status = 'running'
                    """,
                    ("Application closed before the conversion finished", now),
                )
                self._commit(connection)
            except Exception:
                self._rollback(connection)
                raise

    @staticmethod
    def _values(job: ConversionJob) -> tuple[object, ...]:
        additional = json.dumps(
            [str(path) for path in job.additional_input_paths],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        error = (
            job.error_message[:_MAX_HISTORY_ERROR_CHARS]
            if job.error_message is not None
            else None
        )
        return (
            job.job_id,
            str(job.input_path),
            str(job.output_path),
            additional,
            job.status.value,
            float(job.progress.percentage),
            job.progress.message[:500],
            job.progress.completed_units,
            job.progress.total_units,
            _serialize_datetime(job.created_at),
            _serialize_datetime(job.started_at),
            _serialize_datetime(job.finished_at),
            error,
        )

    @staticmethod
    def _from_row(row: sqlite3.Row) -> ConversionJob:
        try:
            additional = json.loads(row["additional_input_paths"])
            if not isinstance(additional, list) or not all(
                isinstance(item, str) for item in additional
            ):
                raise ValueError("Additional input path data is invalid")
            progress = ConversionProgress(
                percentage=float(row["progress_percentage"]),
                message=str(row["progress_message"]),
                completed_units=row["progress_completed_units"],
                total_units=row["progress_total_units"],
            )
            return ConversionJob(
                input_path=Path(row["input_path"]),
                output_path=Path(row["output_path"]),
                job_id=str(row["job_id"]),
                status=JobStatus(row["status"]),
                progress=progress,
                created_at=_deserialize_datetime(row["created_at"]),
                started_at=_deserialize_datetime(row["started_at"]),
                finished_at=_deserialize_datetime(row["finished_at"]),
                error_message=row["error_message"],
                options={},
                additional_input_paths=tuple(Path(item) for item in additional),
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise JobError("Stored job history record is invalid") from exc

    def _prune(self, connection: sqlite3.Connection) -> None:
        connection.execute(
            """
            DELETE FROM job_history
            WHERE job_id IN (
                SELECT job_id FROM (
                    SELECT job_id,
                           ROW_NUMBER() OVER (ORDER BY created_at DESC, job_id DESC) AS row_number
                    FROM job_history
                    WHERE status IN ('completed', 'failed', 'cancelled')
                )
                WHERE row_number > ?
            )
            """,
            (self.max_history_entries,),
        )
        if self.history_retention_days:
            cutoff = _serialize_datetime(
                _utc_now() - timedelta(days=self.history_retention_days)
            )
            connection.execute(
                """
                DELETE FROM job_history
                WHERE status IN ('completed', 'failed', 'cancelled')
                  AND COALESCE(finished_at, created_at) < ?
                """,
                (cutoff,),
            )

    def add(self, job: ConversionJob) -> None:
        if not isinstance(job, ConversionJob):
            raise ValueError("job must be a ConversionJob")
        values = self._values(job)
        with self._connection() as connection:
            self._begin(connection)
            try:
                connection.execute(
                    """
                    INSERT INTO job_history (
                        job_id, input_path, output_path, additional_input_paths,
                        status, progress_percentage, progress_message,
                        progress_completed_units, progress_total_units,
                        created_at, started_at, finished_at, error_message
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    values,
                )
                self._prune(connection)
                self._commit(connection)
            except sqlite3.IntegrityError as exc:
                self._rollback(connection)
                raise DuplicateJobError(f"Job already exists: {job.job_id}") from exc
            except Exception:
                self._rollback(connection)
                raise

    def get(self, job_id: str) -> ConversionJob:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM job_history WHERE job_id = ?",
                (job_id,),
            ).fetchone()
        if row is None:
            raise JobNotFoundError(f"Job not found: {job_id}")
        return self._from_row(row)

    def update(self, job: ConversionJob) -> None:
        if not isinstance(job, ConversionJob):
            raise ValueError("job must be a ConversionJob")
        values = self._values(job)
        with self._connection() as connection:
            self._begin(connection)
            try:
                cursor = connection.execute(
                    """
                    UPDATE job_history SET
                        input_path = ?,
                        output_path = ?,
                        additional_input_paths = ?,
                        status = ?,
                        progress_percentage = ?,
                        progress_message = ?,
                        progress_completed_units = ?,
                        progress_total_units = ?,
                        created_at = ?,
                        started_at = ?,
                        finished_at = ?,
                        error_message = ?
                    WHERE job_id = ?
                    """,
                    values[1:] + (values[0],),
                )
                if cursor.rowcount != 1:
                    raise JobNotFoundError(f"Job not found: {job.job_id}")
                self._prune(connection)
                self._commit(connection)
            except Exception:
                self._rollback(connection)
                raise

    def list_all(self) -> tuple[ConversionJob, ...]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM job_history ORDER BY created_at DESC, job_id DESC"
            ).fetchall()
        return tuple(self._from_row(row) for row in rows)


    def clear_terminal(self) -> int:
        """Delete completed, failed, and cancelled records, preserving active jobs."""
        with self._connection() as connection:
            self._begin(connection)
            try:
                cursor = connection.execute(
                    """
                    DELETE FROM job_history
                    WHERE status IN ('completed', 'failed', 'cancelled')
                    """
                )
                deleted = int(cursor.rowcount)
                self._commit(connection)
                return deleted
            except Exception:
                self._rollback(connection)
                raise

    def delete_terminal(self, job_id: str) -> bool:
        """Delete one terminal row without allowing active-job deletion."""
        if not isinstance(job_id, str) or not job_id.strip():
            raise ValueError("job_id must be non-empty text")
        with self._connection() as connection:
            self._begin(connection)
            try:
                cursor = connection.execute(
                    """
                    DELETE FROM job_history
                    WHERE job_id = ?
                      AND status IN ('completed', 'failed', 'cancelled')
                    """,
                    (job_id,),
                )
                deleted = cursor.rowcount > 0
                self._commit(connection)
                return deleted
            except Exception:
                self._rollback(connection)
                raise

    def set_retention_limit(self, max_entries: int) -> None:
        """Set the terminal-history limit and immediately prune older records."""
        if (
            isinstance(max_entries, bool)
            or not isinstance(max_entries, int)
            or max_entries < 1
        ):
            raise ValueError("max_entries must be a positive integer")
        with self._connection() as connection:
            self._begin(connection)
            try:
                self.max_history_entries = max_entries
                self._prune(connection)
                self._commit(connection)
            except Exception:
                self._rollback(connection)
                raise


    def set_retention_days(self, retention_days: int) -> None:
        """Set terminal-record age retention; zero disables age-based pruning."""
        if (
            isinstance(retention_days, bool)
            or not isinstance(retention_days, int)
            or not 0 <= retention_days <= 3650
        ):
            raise ValueError("retention_days must be between 0 and 3650")
        with self._connection() as connection:
            self._begin(connection)
            previous = self.history_retention_days
            try:
                self.history_retention_days = retention_days
                self._prune(connection)
                self._commit(connection)
            except Exception:
                self.history_retention_days = previous
                self._rollback(connection)
                raise

    def _prune_history(self) -> None:
        """Apply configured history limits when the repository is opened."""
        with self._connection() as connection:
            self._begin(connection)
            try:
                self._prune(connection)
                self._commit(connection)
            except Exception:
                self._rollback(connection)
                raise
