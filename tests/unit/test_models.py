"""Tests for shared application data contracts."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.models import (
    ConversionJob,
    ConversionProgress,
    FileFormat,
    JobStatus,
)


def test_file_format_normalizes_extensions():
    file_format = FileFormat(
        format_id=" PDF ",
        extensions=("PDF", ".pdf"),
        mime_types=("APPLICATION/PDF",),
    )

    assert file_format.format_id == "pdf"
    assert file_format.extensions == (".pdf", ".pdf")
    assert file_format.mime_types == ("application/pdf",)
    assert file_format.matches_path("report.PDF")


def test_file_format_rejects_invalid_extension():
    with pytest.raises(ValueError):
        FileFormat(format_id="pdf", extensions=("../pdf",))


def test_job_status_values():
    assert JobStatus.PENDING.value == "pending"
    assert JobStatus.RUNNING.value == "running"
    assert JobStatus.COMPLETED.value == "completed"
    assert JobStatus.FAILED.value == "failed"
    assert JobStatus.CANCELLED.value == "cancelled"


def test_conversion_progress_validates_percentage():
    progress = ConversionProgress(
        percentage=50,
        message="Processing",
        completed_units=5,
        total_units=10,
    )

    assert progress.percentage == 50

    with pytest.raises(ValueError):
        ConversionProgress(percentage=101)


def test_conversion_progress_rejects_invalid_units():
    with pytest.raises(ValueError):
        ConversionProgress(
            percentage=50,
            completed_units=11,
            total_units=10,
        )


def test_conversion_job_creates_unique_ids(tmp_path: Path):
    first = ConversionJob(
        input_path=tmp_path / "input.pdf",
        output_path=tmp_path / "output.png",
    )
    second = ConversionJob(
        input_path=tmp_path / "input.pdf",
        output_path=tmp_path / "output.jpg",
    )

    assert first.job_id != second.job_id
    assert first.status is JobStatus.PENDING
    assert first.progress.percentage == 0


def test_conversion_job_options_are_read_only(tmp_path: Path):
    options = {"quality": 90}

    job = ConversionJob(
        input_path=tmp_path / "input.pdf",
        output_path=tmp_path / "output.png",
        options=options,
    )

    options["quality"] = 10

    assert job.options["quality"] == 90

    with pytest.raises(TypeError):
        job.options["quality"] = 50


def test_conversion_job_rejects_same_input_and_output(tmp_path: Path):
    path = tmp_path / "same.pdf"

    with pytest.raises(ValueError):
        ConversionJob(input_path=path, output_path=path)


def test_conversion_job_requires_timezone_aware_datetime(tmp_path: Path):
    with pytest.raises(ValueError):
        ConversionJob(
            input_path=tmp_path / "input.pdf",
            output_path=tmp_path / "output.png",
            created_at=datetime.now(),
        )


def test_conversion_job_rejects_started_before_created(tmp_path: Path):
    now = datetime.now(timezone.utc)

    with pytest.raises(ValueError):
        ConversionJob(
            input_path=tmp_path / "input.pdf",
            output_path=tmp_path / "output.png",
            created_at=now,
            started_at=now - timedelta(seconds=1),
        )



def test_conversion_job_preserves_additional_input_paths(tmp_path):
    primary = tmp_path / "first.pdf"
    secondary = tmp_path / "second.pdf"
    output = tmp_path / "merged.pdf"

    job = ConversionJob(
        input_path=primary,
        output_path=output,
        additional_input_paths=(secondary,),
    )

    assert job.additional_input_paths == (secondary,)


@pytest.mark.parametrize(
    "additional",
    [
        "second.pdf",
        tuple(Path(f"secondary-{index}.pdf") for index in range(51)),
    ],
)
def test_conversion_job_rejects_invalid_additional_inputs(tmp_path, additional):
    with pytest.raises(ValueError):
        ConversionJob(
            input_path=tmp_path / "first.pdf",
            output_path=tmp_path / "output.pdf",
            additional_input_paths=additional,
        )


def test_conversion_job_rejects_duplicate_primary_and_additional_path(tmp_path):
    primary = tmp_path / "first.pdf"
    with pytest.raises(ValueError, match="unique"):
        ConversionJob(
            input_path=primary,
            output_path=tmp_path / "output.pdf",
            additional_input_paths=(primary,),
        )
