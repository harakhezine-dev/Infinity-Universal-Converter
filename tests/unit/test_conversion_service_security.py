"""Security regression tests for conversion publication."""
import logging
import os
import shutil
import tempfile
from pathlib import Path

import pytest

from app.core.errors import ConversionError, OutputExistsError
from app.engines.base import BaseConversionEngine, ConversionRequest, ConversionResult
from app.engines.registry import EngineRegistry
from app.security.errors import InvalidInputFileError, InvalidOutputPathError
from app.security.path_validator import PathValidator
from app.services.conversion_service import ConversionService


class CopyTextEngine(BaseConversionEngine):
    @property
    def engine_id(self):
        return "copy-text"

    @property
    def name(self):
        return "Copy text test engine"

    @property
    def supported_input_formats(self):
        return frozenset({"txt"})

    @property
    def supported_output_formats(self):
        return frozenset({"md"})

    def convert(self, request: ConversionRequest) -> ConversionResult:
        request.output_path.write_text(
            request.input_path.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        return ConversionResult(
            request.input_path,
            request.output_path,
            self.engine_id,
            request.output_path.stat().st_size,
        )


class FailingEngine(CopyTextEngine):
    def convert(self, request: ConversionRequest) -> ConversionResult:
        request.output_path.write_text("partial", encoding="utf-8")
        raise RuntimeError("simulated engine failure")


class MutatingSourceEngine(CopyTextEngine):
    def __init__(self, original_source: Path):
        self.original_source = original_source

    def convert(self, request: ConversionRequest) -> ConversionResult:
        self.original_source.write_text(
            "changed-after-snapshot",
            encoding="utf-8",
        )
        return super().convert(request)


class ConcurrentOutputEngine(CopyTextEngine):
    def __init__(self, destination: Path):
        self.destination = destination

    def convert(self, request: ConversionRequest) -> ConversionResult:
        self.destination.write_text(
            "created concurrently",
            encoding="utf-8",
        )
        return super().convert(request)


def build_service(engine: BaseConversionEngine | None = None) -> ConversionService:
    registry = EngineRegistry()
    registry.register(engine or CopyTextEngine())
    return ConversionService(registry)


def assert_no_staging_dirs(parent: Path) -> None:
    assert list(parent.glob(".infinity-converter-*")) == []


def test_service_executes_engine_and_atomically_publishes_output(tmp_path):
    source = tmp_path / "source.txt"
    destination = tmp_path / "nested" / "output.md"
    source.write_text("Infinity", encoding="utf-8")

    result = build_service().convert(ConversionRequest(source, destination))

    assert destination.read_text(encoding="utf-8") == "Infinity"
    assert result.engine_id == "copy-text"
    assert result.input_path == source.resolve()
    assert result.output_path == destination.resolve()
    assert result.bytes_written == destination.stat().st_size
    assert_no_staging_dirs(destination.parent)


def test_service_uses_snapshot_when_original_changes_during_conversion(tmp_path):
    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("original-content", encoding="utf-8")

    result = build_service(MutatingSourceEngine(source)).convert(
        ConversionRequest(source, destination)
    )

    assert source.read_text(encoding="utf-8") == "changed-after-snapshot"
    assert destination.read_text(encoding="utf-8") == "original-content"
    assert result.input_path == source.resolve()
    assert_no_staging_dirs(tmp_path)


def test_service_refuses_overwrite_by_default(tmp_path):
    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("source", encoding="utf-8")
    destination.write_text("existing", encoding="utf-8")

    with pytest.raises(OutputExistsError):
        build_service().convert(ConversionRequest(source, destination))

    assert destination.read_text(encoding="utf-8") == "existing"


def test_service_preserves_existing_output_when_engine_fails(tmp_path):
    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("source", encoding="utf-8")
    destination.write_text("keep-this", encoding="utf-8")

    if os.name == "nt":
        with pytest.raises(OutputExistsError, match="not supported"):
            build_service(FailingEngine()).convert(
                ConversionRequest(source, destination, overwrite=True)
            )
    else:
        with pytest.raises(ConversionError):
            build_service(FailingEngine()).convert(
                ConversionRequest(source, destination, overwrite=True)
            )

    assert destination.read_text(encoding="utf-8") == "keep-this"
    assert_no_staging_dirs(tmp_path)


def test_service_refuses_target_created_during_conversion_even_when_overwrite_requested(
    tmp_path,
):
    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("source", encoding="utf-8")

    with pytest.raises(OutputExistsError):
        build_service(ConcurrentOutputEngine(destination)).convert(
            ConversionRequest(source, destination, overwrite=True)
        )

    assert destination.read_text(encoding="utf-8") == "created concurrently"
    assert_no_staging_dirs(tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="Windows-specific secure overwrite policy")
def test_windows_refuses_overwrite_of_existing_destination(tmp_path):
    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("new-content", encoding="utf-8")
    destination.write_text("original-target", encoding="utf-8")

    with pytest.raises(OutputExistsError, match="not supported"):
        build_service().convert(
            ConversionRequest(source, destination, overwrite=True)
        )

    assert destination.read_text(encoding="utf-8") == "original-target"
    assert_no_staging_dirs(tmp_path)


def test_service_rejects_symlink_input(tmp_path):
    target = tmp_path / "target.txt"
    target.write_text("source", encoding="utf-8")
    link = tmp_path / "linked.txt"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks are not available in this environment")

    with pytest.raises(InvalidInputFileError):
        build_service().convert(
            ConversionRequest(link, tmp_path / "output.md")
        )


def test_service_rejects_symlink_output_even_with_overwrite(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("source", encoding="utf-8")
    protected = tmp_path / "protected.md"
    protected.write_text("do not overwrite", encoding="utf-8")
    link = tmp_path / "output.md"
    try:
        link.symlink_to(protected)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks are not available in this environment")

    with pytest.raises(InvalidOutputPathError):
        build_service().convert(
            ConversionRequest(source, link, overwrite=True)
        )
    assert protected.read_text(encoding="utf-8") == "do not overwrite"


def test_service_rejects_hard_link_alias_to_input(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("source", encoding="utf-8")
    alias = tmp_path / "output.md"
    try:
        alias.hardlink_to(source)
    except (OSError, NotImplementedError):
        pytest.skip("Hard links are not available in this environment")

    with pytest.raises(InvalidOutputPathError):
        build_service().convert(
            ConversionRequest(source, alias, overwrite=True)
        )
    assert source.read_text(encoding="utf-8") == "source"


def test_service_rejects_engine_byte_count_mismatch(tmp_path):
    class WrongCountEngine(CopyTextEngine):
        def convert(self, request):
            result = super().convert(request)
            return ConversionResult(
                result.input_path,
                result.output_path,
                result.engine_id,
                result.bytes_written + 1,
            )

    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("source", encoding="utf-8")

    with pytest.raises(ConversionError, match="byte count"):
        build_service(WrongCountEngine()).convert(
            ConversionRequest(source, destination)
        )

    assert not destination.exists()
    assert_no_staging_dirs(tmp_path)


def test_service_rejects_engine_returning_wrong_engine_id(tmp_path):
    class WrongIdEngine(CopyTextEngine):
        def convert(self, request):
            result = super().convert(request)
            return ConversionResult(
                result.input_path,
                result.output_path,
                "unexpected-engine",
                result.bytes_written,
            )

    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("source", encoding="utf-8")

    with pytest.raises(ConversionError, match="engine ID"):
        build_service(WrongIdEngine()).convert(
            ConversionRequest(source, destination)
        )

    assert not destination.exists()
    assert_no_staging_dirs(tmp_path)


@pytest.mark.skipif(os.name == "nt", reason="renameat2 is POSIX-specific")
def test_service_refuses_target_swapped_at_publication(tmp_path, monkeypatch):
    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("new-content", encoding="utf-8")
    destination.write_text("original-target", encoding="utf-8")

    original_renameat2 = ConversionService._renameat2
    injected = {"done": False}

    def race_before_exchange(
        source_name,
        destination_name,
        *,
        src_dir_fd,
        dst_dir_fd,
        flags,
    ):
        if flags == 2 and not injected["done"]:
            injected["done"] = True
            raced_target = tmp_path / "raced-target.tmp"
            raced_target.write_text("concurrent-target", encoding="utf-8")
            os.replace(raced_target, destination)
        return original_renameat2(
            source_name,
            destination_name,
            src_dir_fd=src_dir_fd,
            dst_dir_fd=dst_dir_fd,
            flags=flags,
        )

    monkeypatch.setattr(
        ConversionService,
        "_renameat2",
        staticmethod(race_before_exchange),
    )

    with pytest.raises(OutputExistsError, match="immediately before publication"):
        build_service().convert(
            ConversionRequest(source, destination, overwrite=True)
        )

    assert destination.read_text(encoding="utf-8") == "concurrent-target"
    assert_no_staging_dirs(tmp_path)


@pytest.mark.skipif(os.name == "nt", reason="renameat2 is POSIX-specific")
def test_failed_atomic_rollback_preserves_recovery_data(tmp_path, monkeypatch):
    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("new-content", encoding="utf-8")
    destination.write_text("original-target", encoding="utf-8")

    original_renameat2 = ConversionService._renameat2
    exchange_calls = {"count": 0}

    def fail_rollback(
        source_name,
        destination_name,
        *,
        src_dir_fd,
        dst_dir_fd,
        flags,
    ):
        if flags == 2:
            exchange_calls["count"] += 1
            if exchange_calls["count"] == 1:
                raced_target = tmp_path / "raced-target.tmp"
                raced_target.write_text("concurrent-target", encoding="utf-8")
                os.replace(raced_target, destination)
            else:
                raise OSError(5, "simulated rollback failure")
        return original_renameat2(
            source_name,
            destination_name,
            src_dir_fd=src_dir_fd,
            dst_dir_fd=dst_dir_fd,
            flags=flags,
        )

    monkeypatch.setattr(
        ConversionService,
        "_renameat2",
        staticmethod(fail_rollback),
    )

    with pytest.raises(ConversionError, match="recovery data remains"):
        build_service().convert(
            ConversionRequest(source, destination, overwrite=True)
        )

    recovery_directories = list(tmp_path.glob(".infinity-converter-*"))
    assert len(recovery_directories) == 1
    assert (recovery_directories[0] / "output.md").read_text(
        encoding="utf-8"
    ) == "concurrent-target"
    assert destination.read_text(encoding="utf-8") == "new-content"


@pytest.mark.skipif(os.name != "nt", reason="Windows-specific no-replace publication")
def test_windows_does_not_overwrite_destination_created_at_publish(
    tmp_path, monkeypatch
):
    from app.security import windows_publication

    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("new-content", encoding="utf-8")
    original_rename = windows_publication._rename_relative
    injected = {"done": False}

    def create_destination_before_handle_rename(
        kernel32,
        source_handle,
        destination_directory_handle,
        destination_name,
        destination_path,
    ):
        if not injected["done"]:
            injected["done"] = True
            destination_path.write_text(
                "concurrent-target",
                encoding="utf-8",
            )
        return original_rename(
            kernel32,
            source_handle,
            destination_directory_handle,
            destination_name,
            destination_path,
        )

    monkeypatch.setattr(
        windows_publication,
        "_rename_relative",
        create_destination_before_handle_rename,
    )

    with pytest.raises(OutputExistsError):
        build_service().convert(
            ConversionRequest(source, destination, overwrite=True)
        )

    assert destination.read_text(encoding="utf-8") == "concurrent-target"
    assert_no_staging_dirs(tmp_path)


@pytest.mark.skipif(os.name == "nt", reason="POSIX atomic replacement test")
def test_posix_successfully_overwrites_only_unchanged_target(tmp_path):
    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("new-content", encoding="utf-8")
    destination.write_text("old-content", encoding="utf-8")

    result = build_service().convert(
        ConversionRequest(source, destination, overwrite=True)
    )

    assert destination.read_text(encoding="utf-8") == "new-content"
    assert result.bytes_written == len("new-content")
    assert_no_staging_dirs(tmp_path)


@pytest.mark.skipif(os.name == "nt", reason="POSIX target fingerprint test")
def test_existing_target_same_size_rewrite_is_detected(tmp_path):
    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("source", encoding="utf-8")
    destination.write_text("original", encoding="utf-8")
    original_stat = destination.stat()

    class SameSizeMutationEngine(CopyTextEngine):
        def convert(self, request):
            destination.write_text("modified", encoding="utf-8")
            os.utime(
                destination,
                ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns),
            )
            return super().convert(request)

    with pytest.raises(OutputExistsError, match="metadata changed"):
        build_service(SameSizeMutationEngine()).convert(
            ConversionRequest(source, destination, overwrite=True)
        )

    assert destination.read_text(encoding="utf-8") == "modified"
    assert_no_staging_dirs(tmp_path)



def test_staging_cleanup_failure_after_publish_keeps_success_and_logs_recovery_path(
    tmp_path, monkeypatch, caplog
):
    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("committed content", encoding="utf-8")

    def fail_cleanup(path):
        raise PermissionError("simulated locked staging directory")

    monkeypatch.setattr(
        ConversionService,
        "_remove_staging_directory",
        staticmethod(fail_cleanup),
    )

    with caplog.at_level(logging.ERROR, logger="infinity_converter"):
        result = build_service().convert(ConversionRequest(source, destination))

    assert destination.read_text(encoding="utf-8") == "committed content"
    assert result.output_path == destination.resolve()
    assert "Output staging directory cleanup failed" in caplog.text
    assert "remove the path manually" in caplog.text.lower()
    leftovers = list(tmp_path.glob(".infinity-converter-*"))
    assert len(leftovers) == 1
    monkeypatch.undo()
    shutil.rmtree(leftovers[0])


def test_staging_cleanup_failure_does_not_mask_conversion_error(tmp_path, monkeypatch, caplog):
    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("source", encoding="utf-8")

    def fail_cleanup(path):
        raise PermissionError("simulated locked staging directory")

    monkeypatch.setattr(
        ConversionService,
        "_remove_staging_directory",
        staticmethod(fail_cleanup),
    )

    with caplog.at_level(logging.ERROR, logger="infinity_converter"):
        with pytest.raises(ConversionError, match="Conversion failed using engine") as caught:
            build_service(FailingEngine()).convert(ConversionRequest(source, destination))

    assert "simulated engine failure" in str(caught.value.__cause__)
    assert any("Output staging directory cleanup failed" in note for note in caught.value.__notes__)
    assert "Output staging directory cleanup failed" in caplog.text
    leftovers = list(tmp_path.glob(".infinity-converter-*"))
    assert len(leftovers) == 1
    monkeypatch.undo()
    shutil.rmtree(leftovers[0])


def test_input_workspace_cleanup_failure_is_logged_without_false_job_failure(
    tmp_path, monkeypatch, caplog
):
    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("workspace data", encoding="utf-8")
    workspace = tmp_path / "infinity-converter-input-retained"

    class LockedTemporaryDirectory:
        def __init__(self, *, prefix):
            self.name = str(workspace)
            workspace.mkdir()

        def cleanup(self):
            raise PermissionError("simulated locked input workspace")

    monkeypatch.setattr(tempfile, "TemporaryDirectory", LockedTemporaryDirectory)

    with caplog.at_level(logging.ERROR, logger="infinity_converter"):
        result = build_service().convert(ConversionRequest(source, destination))

    assert destination.read_text(encoding="utf-8") == "workspace data"
    assert result.bytes_written == len("workspace data")
    assert "Input snapshot workspace cleanup failed" in caplog.text
    snapshots = list(workspace.glob("input-*.txt"))
    assert len(snapshots) == 1
    assert snapshots[0].read_text(encoding="utf-8") == "workspace data"
    shutil.rmtree(workspace)


@pytest.mark.skipif(os.name != "nt", reason="Windows sharing-mode regression")
def test_windows_locked_input_fails_closed(tmp_path):
    from app.security import windows_publication

    source = tmp_path / "locked.txt"
    source.write_text("locked input", encoding="utf-8")
    kernel32 = windows_publication._load_kernel32()
    handle = windows_publication._open_handle(
        kernel32,
        source,
        access=windows_publication._GENERIC_READ,
        flags=0,
        share=0,
    )
    try:
        with pytest.raises(InvalidInputFileError):
            PathValidator().validate_input(source)
    finally:
        kernel32.CloseHandle(handle)


@pytest.mark.skipif(os.name != "nt", reason="Windows directory sharing-mode regression")
def test_windows_locked_output_directory_fails_closed(tmp_path):
    from app.security import windows_publication

    source = tmp_path / "source.txt"
    output_directory = tmp_path / "locked-output"
    output_directory.mkdir()
    source.write_text("source", encoding="utf-8")
    kernel32 = windows_publication._load_kernel32()
    handle = windows_publication._open_handle(
        kernel32,
        output_directory,
        access=windows_publication._FILE_READ_ATTRIBUTES,
        flags=windows_publication._FILE_FLAG_BACKUP_SEMANTICS,
        share=windows_publication._FILE_SHARE_READ | windows_publication._FILE_SHARE_WRITE,
    )
    try:
        with pytest.raises(InvalidOutputPathError):
            build_service().convert(
                ConversionRequest(source, output_directory / "output.md")
            )
        assert not (output_directory / "output.md").exists()
    finally:
        kernel32.CloseHandle(handle)
