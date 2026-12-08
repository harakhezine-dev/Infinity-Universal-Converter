"""Tests for persistent, privacy-aware SQLite conversion history."""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.jobs import (
    DuplicateJobError,
    InMemoryJobRepository,
    JobManager,
    JobNotFoundError,
    SQLiteJobRepository,
)
from app.jobs.errors import JobError
from app.models.contracts import (
    ConversionJob,
    ConversionProgress,
    JobStatus,
)


def _job(tmp_path: Path, **kwargs) -> ConversionJob:
    return ConversionJob(
        input_path=tmp_path / "input.pdf",
        output_path=tmp_path / "output.png",
        **kwargs,
    )


def test_sqlite_repository_persists_job_across_instances(tmp_path):
    database = tmp_path / "history.sqlite3"
    original = _job(
        tmp_path,
        options={"password": "private-pdf-password", "dpi": 200},
        additional_input_paths=(tmp_path / "second.pdf",),
    )

    SQLiteJobRepository(database).add(original)
    restored = SQLiteJobRepository(database).get(original.job_id)

    assert restored.job_id == original.job_id
    assert restored.input_path == original.input_path
    assert restored.output_path == original.output_path
    assert restored.additional_input_paths == original.additional_input_paths
    assert restored.status is JobStatus.PENDING
    assert restored.created_at == original.created_at
    assert dict(restored.options) == {}


def test_job_manager_can_use_persistent_repository(tmp_path):
    database = tmp_path / "history.sqlite3"
    manager = JobManager(SQLiteJobRepository(database))
    created = manager.create_job(
        tmp_path / "source.txt",
        tmp_path / "destination.md",
        options={"password": "must-not-be-stored"},
    )
    manager.start_job(created.job_id)
    manager.update_progress(
        created.job_id,
        ConversionProgress(25, "Processing"),
    )
    manager.complete_job(created.job_id)

    restored = SQLiteJobRepository(database).get(created.job_id)

    assert restored.status is JobStatus.COMPLETED
    assert restored.progress.percentage == 100
    assert restored.progress.message == "Completed"
    assert restored.started_at is not None
    assert restored.finished_at is not None
    assert dict(restored.options) == {}


def test_sqlite_repository_never_writes_conversion_options_or_password(
    tmp_path,
):
    database = tmp_path / "history.sqlite3"
    repo = SQLiteJobRepository(database)
    job = _job(
        tmp_path,
        options={
            "password": "IUC-SECRET-PDF-PASSWORD",
            "api_token": "not-for-history",
            "quality": 90,
        },
    )
    repo.add(job)

    raw = database.read_bytes()
    assert b"IUC-SECRET-PDF-PASSWORD" not in raw
    assert b"not-for-history" not in raw
    assert b"quality" not in raw


def test_sqlite_repository_updates_and_lists_in_newest_first_order(tmp_path):
    database = tmp_path / "history.sqlite3"
    repo = SQLiteJobRepository(database)
    oldest = _job(
        tmp_path,
        job_id="oldest",
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    newest = ConversionJob(
        input_path=tmp_path / "second.pdf",
        output_path=tmp_path / "second.png",
        job_id="newest",
        created_at=datetime(2026, 2, 1, tzinfo=timezone.utc),
    )
    repo.add(oldest)
    repo.add(newest)

    updated = ConversionJob(
        input_path=oldest.input_path,
        output_path=oldest.output_path,
        job_id=oldest.job_id,
        status=JobStatus.RUNNING,
        progress=ConversionProgress(40, "Converting"),
        created_at=oldest.created_at,
        started_at=datetime(2026, 1, 1, 0, 1, tzinfo=timezone.utc),
    )
    repo.update(updated)

    records = repo.list_all()
    assert [record.job_id for record in records] == ["newest", "oldest"]
    assert records[1].status is JobStatus.RUNNING
    assert records[1].progress.percentage == 40


def test_sqlite_repository_rejects_duplicate_job_ids(tmp_path):
    repo = SQLiteJobRepository(tmp_path / "history.sqlite3")
    job = _job(tmp_path)
    repo.add(job)

    with pytest.raises(DuplicateJobError):
        repo.add(job)


def test_sqlite_repository_raises_for_unknown_jobs(tmp_path):
    repo = SQLiteJobRepository(tmp_path / "history.sqlite3")

    with pytest.raises(JobNotFoundError):
        repo.get("unknown")

    with pytest.raises(JobNotFoundError):
        repo.update(_job(tmp_path, job_id="unknown"))


def test_sqlite_repository_marks_interrupted_running_jobs_failed(tmp_path):
    database = tmp_path / "history.sqlite3"
    original = _job(tmp_path)
    first = SQLiteJobRepository(database)
    first.add(original)
    manager = JobManager(first)
    manager.start_job(original.job_id)

    restored = SQLiteJobRepository(database).get(original.job_id)

    assert restored.status is JobStatus.FAILED
    assert restored.finished_at is not None
    assert "closed before the conversion finished" in restored.error_message


def test_sqlite_repository_prunes_old_terminal_records(tmp_path):
    database = tmp_path / "history.sqlite3"
    repo = SQLiteJobRepository(database, max_history_entries=2)
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)

    for index in range(3):
        job = _job(
            tmp_path,
            job_id=f"job-{index}",
            status=JobStatus.COMPLETED,
            progress=ConversionProgress(100, "Completed"),
            created_at=base + timedelta(days=index),
            started_at=base + timedelta(days=index, seconds=1),
            finished_at=base + timedelta(days=index, seconds=2),
        )
        repo.add(job)

    assert {job.job_id for job in repo.list_all()} == {"job-1", "job-2"}


def test_sqlite_repository_does_not_prune_active_jobs(tmp_path):
    database = tmp_path / "history.sqlite3"
    repo = SQLiteJobRepository(database, max_history_entries=1)
    created = datetime.now(timezone.utc) - timedelta(minutes=1)
    repo.add(
        _job(
            tmp_path,
            job_id="active",
            status=JobStatus.RUNNING,
            created_at=created,
            started_at=created + timedelta(seconds=1),
        )
    )
    for index in range(2):
        finished_created_at = (
            datetime.now(timezone.utc)
            - timedelta(seconds=10)
            + timedelta(seconds=index * 3)
        )
        repo.add(
            ConversionJob(
                input_path=tmp_path / f"finished-{index}.pdf",
                output_path=tmp_path / f"finished-{index}.png",
                job_id=f"finished-{index}",
                status=JobStatus.COMPLETED,
                progress=ConversionProgress(100, "Completed"),
                created_at=finished_created_at,
                started_at=finished_created_at + timedelta(seconds=1),
                finished_at=finished_created_at + timedelta(seconds=2),
            )
        )

    assert {job.job_id for job in repo.list_all()} == {"active", "finished-1"}


def test_sqlite_repository_rejects_symlink_database(tmp_path):
    target = tmp_path / "target.sqlite3"
    target.write_bytes(b"not-an-iuc-history-file")
    database = tmp_path / "history.sqlite3"
    try:
        database.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not permitted in this environment")

    with pytest.raises(JobError, match="regular non-reparse file"):
        SQLiteJobRepository(database)

    assert target.read_bytes() == b"not-an-iuc-history-file"


def test_sqlite_repository_rejects_database_with_unknown_schema(tmp_path):
    database = tmp_path / "history.sqlite3"
    connection = sqlite3.connect(database)
    try:
        connection.execute("PRAGMA user_version = 999")
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(JobError, match="Unsupported job history schema version"):
        SQLiteJobRepository(database)


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission-mode verification")
def test_sqlite_history_database_is_private_to_the_user(tmp_path):
    database = tmp_path / "history.sqlite3"
    SQLiteJobRepository(database)
    assert database.stat().st_mode & 0o777 == 0o600



def test_sqlite_repository_deletes_only_terminal_records(tmp_path):
    repo = SQLiteJobRepository(tmp_path / "history.sqlite3")
    completed = _job(
        tmp_path,
        job_id="completed-record",
        status=JobStatus.COMPLETED,
        progress=ConversionProgress(100, "Completed"),
    )
    active_created_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    active = _job(
        tmp_path,
        job_id="active-record",
        status=JobStatus.RUNNING,
        created_at=active_created_at,
        started_at=active_created_at + timedelta(seconds=1),
    )
    repo.add(completed)
    repo.add(active)

    assert repo.delete_terminal("active-record") is False
    assert repo.get("active-record").status is JobStatus.RUNNING
    assert repo.delete_terminal("completed-record") is True
    assert [job.job_id for job in repo.list_all()] == ["active-record"]
    assert repo.delete_terminal("completed-record") is False


def test_sqlite_repository_age_retention_prunes_only_expired_terminal_jobs(tmp_path):
    database = tmp_path / "history.sqlite3"
    now = datetime.now(timezone.utc)
    repo = SQLiteJobRepository(database, history_retention_days=30)

    expired_terminal = _job(
        tmp_path,
        job_id="expired-terminal",
        status=JobStatus.COMPLETED,
        progress=ConversionProgress(100, "Completed"),
        created_at=now - timedelta(days=90),
        started_at=now - timedelta(days=90) + timedelta(seconds=1),
        finished_at=now - timedelta(days=89),
    )
    recent_terminal = _job(
        tmp_path,
        job_id="recent-terminal",
        status=JobStatus.COMPLETED,
        progress=ConversionProgress(100, "Completed"),
        created_at=now - timedelta(days=20),
        started_at=now - timedelta(days=20) + timedelta(seconds=1),
        finished_at=now - timedelta(days=19),
    )
    old_active = _job(
        tmp_path,
        job_id="old-active",
        status=JobStatus.RUNNING,
        created_at=now - timedelta(days=120),
        started_at=now - timedelta(days=120) + timedelta(seconds=1),
    )

    repo.add(expired_terminal)
    repo.add(recent_terminal)
    repo.add(old_active)

    assert {job.job_id for job in repo.list_all()} == {
        "recent-terminal",
        "old-active",
    }


def test_sqlite_repository_age_retention_can_be_enabled_and_disabled(tmp_path):
    database = tmp_path / "history.sqlite3"
    old_created = datetime.now(timezone.utc) - timedelta(days=60)
    repo = SQLiteJobRepository(database)
    old_job = _job(
        tmp_path,
        job_id="old-record",
        status=JobStatus.COMPLETED,
        progress=ConversionProgress(100, "Completed"),
        created_at=old_created,
        started_at=old_created + timedelta(seconds=1),
        finished_at=old_created + timedelta(seconds=2),
    )
    repo.add(old_job)

    repo.set_retention_days(30)
    with pytest.raises(JobNotFoundError):
        repo.get(old_job.job_id)

    repo.set_retention_days(0)
    # Disabling retention never restores a record already removed.
    assert repo.list_all() == ()


def test_sqlite_repository_age_retention_uses_finish_time_for_terminal_records(tmp_path):
    database = tmp_path / "history.sqlite3"
    now = datetime.now(timezone.utc)
    repo = SQLiteJobRepository(database, history_retention_days=30)
    long_running_but_recently_finished = _job(
        tmp_path,
        job_id="recently-finished",
        status=JobStatus.COMPLETED,
        progress=ConversionProgress(100, "Completed"),
        created_at=now - timedelta(days=90),
        started_at=now - timedelta(days=90) + timedelta(seconds=1),
        finished_at=now - timedelta(days=2),
    )

    repo.add(long_running_but_recently_finished)

    assert repo.get("recently-finished").status is JobStatus.COMPLETED



def test_in_memory_repository_age_retention_prunes_terminal_but_not_active_jobs(
    tmp_path,
):
    now = datetime.now(timezone.utc)
    repo = InMemoryJobRepository(history_retention_days=30)
    expired = _job(
        tmp_path,
        job_id="expired",
        status=JobStatus.COMPLETED,
        created_at=now - timedelta(days=90),
        started_at=now - timedelta(days=90) + timedelta(seconds=1),
        finished_at=now - timedelta(days=80),
    )
    active = _job(
        tmp_path,
        job_id="old-active",
        status=JobStatus.RUNNING,
        created_at=now - timedelta(days=90),
        started_at=now - timedelta(days=90) + timedelta(seconds=1),
    )
    recent = _job(
        tmp_path,
        job_id="recent",
        status=JobStatus.COMPLETED,
        created_at=now - timedelta(days=2),
        started_at=now - timedelta(days=2) + timedelta(seconds=1),
        finished_at=now - timedelta(days=1),
    )
    repo.add(expired)
    repo.add(active)
    repo.add(recent)

    assert [job.job_id for job in repo.list_all()] == [
        "recent",
        "old-active",
    ]


def test_in_memory_repository_history_is_newest_first(tmp_path):
    repo = InMemoryJobRepository()
    old_time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    new_time = datetime(2026, 2, 1, tzinfo=timezone.utc)
    repo.add(_job(tmp_path, job_id="older", created_at=old_time))
    repo.add(_job(tmp_path, job_id="newer", created_at=new_time))

    assert [job.job_id for job in repo.list_all()] == ["newer", "older"]


def test_in_memory_repository_age_retention_is_disabled_by_default(tmp_path):
    repo = InMemoryJobRepository()
    old_time = datetime.now(timezone.utc) - timedelta(days=3650)
    job = _job(
        tmp_path,
        job_id="old-but-retained",
        status=JobStatus.COMPLETED,
        created_at=old_time,
        started_at=old_time + timedelta(seconds=1),
        finished_at=old_time + timedelta(seconds=2),
    )
    repo.add(job)

    assert repo.get(job.job_id).job_id == job.job_id
