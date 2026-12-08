import os
from pathlib import Path

import pytest

from app.core.errors import ConversionError, OutputExistsError
from app.engines.base import BaseConversionEngine, ConversionRequest, ConversionResult
from app.engines.registry import EngineRegistry
from app.services.conversion_service import ConversionService
from app.security.errors import InvalidOutputPathError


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
            request.input_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        return ConversionResult(
            request.input_path,
            request.output_path,
            self.engine_id,
            request.output_path.stat().st_size,
        )


def test_service_executes_engine_and_checks_output(tmp_path):
    source = tmp_path / "source.txt"
    destination = tmp_path / "nested" / "output.md"
    source.write_text("Infinity", encoding="utf-8")
    registry = EngineRegistry()
    registry.register(CopyTextEngine())

    result = ConversionService(registry).convert(
        ConversionRequest(source, destination)
    )

    assert destination.read_text(encoding="utf-8") == "Infinity"
    assert result.engine_id == "copy-text"


def test_service_refuses_overwrite_by_default(tmp_path):
    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("source", encoding="utf-8")
    destination.write_text("existing", encoding="utf-8")
    registry = EngineRegistry()
    registry.register(CopyTextEngine())

    with pytest.raises(OutputExistsError):
        ConversionService(registry).convert(
            ConversionRequest(source, destination)
        )



def test_cancellation_requested_during_engine_prevents_publication(tmp_path):
    from app.jobs import CancellationToken, JobCancelledError

    source = tmp_path / "source.txt"
    destination = tmp_path / "output.md"
    source.write_text("source", encoding="utf-8")
    token = CancellationToken()

    class CancellingEngine(CopyTextEngine):
        def convert(self, request):
            request.output_path.write_text("staged", encoding="utf-8")
            token.request_cancel()
            return ConversionResult(
                request.input_path,
                request.output_path,
                self.engine_id,
                request.output_path.stat().st_size,
            )

    registry = EngineRegistry()
    registry.register(CancellingEngine())
    service = ConversionService(registry)

    with pytest.raises(ConversionError):
        service.convert(
            ConversionRequest(
                source,
                destination,
                cancellation_check=token.raise_if_cancelled,
            )
        )

    assert token.is_cancelled
    assert not destination.exists()
    assert not list(tmp_path.glob(".infinity-converter-*"))


def test_conversion_service_enters_commit_barrier_before_publication(tmp_path):
    from app.jobs import CancellationToken

    source = tmp_path / "source.txt"
    destination = tmp_path / "committed.md"
    source.write_text("commit barrier", encoding="utf-8")
    token = CancellationToken()
    registry = EngineRegistry()
    registry.register(CopyTextEngine())

    result = ConversionService(registry).convert(
        ConversionRequest(
            source,
            destination,
            cancellation_check=token.raise_if_cancelled,
            commit_start=token.begin_commit,
        )
    )

    assert token.is_committing
    assert not token.is_cancelled
    assert destination.read_text(encoding="utf-8") == "commit barrier"
    assert result.output_path == destination


def test_conversion_request_rejects_non_callable_commit_start(tmp_path):
    with pytest.raises(ValueError, match="commit_start"):
        ConversionRequest(
            tmp_path / "source.txt",
            tmp_path / "output.md",
            commit_start="not-callable",
        )


def test_conversion_request_rejects_non_callable_cancellation_check(tmp_path):
    with pytest.raises(ValueError, match="cancellation_check"):
        ConversionRequest(
            tmp_path / "source.txt",
            tmp_path / "output.md",
            cancellation_check="not-callable",
        )



def test_service_snapshots_and_passes_all_merge_inputs(tmp_path):
    first = tmp_path / "first.txt"
    second = tmp_path / "second.txt"
    output = tmp_path / "merged.md"
    first.write_text("first", encoding="utf-8")
    second.write_text("second", encoding="utf-8")

    class MergeTextEngine(CopyTextEngine):
        @property
        def engine_id(self):
            return "merge-text"

        def convert(self, request):
            assert request.additional_input_paths
            contents = [
                request.input_path.read_text(encoding="utf-8"),
                *[
                    path.read_text(encoding="utf-8")
                    for path in request.additional_input_paths
                ],
            ]
            request.output_path.write_text(
                "\\n".join(contents), encoding="utf-8"
            )
            return ConversionResult(
                request.input_path,
                request.output_path,
                self.engine_id,
                request.output_path.stat().st_size,
            )

    registry = EngineRegistry()
    registry.register(MergeTextEngine())
    result = ConversionService(registry).convert(
        ConversionRequest(
            first,
            output,
            additional_input_paths=(second,),
        )
    )

    assert result.bytes_written == output.stat().st_size
    assert output.read_text(encoding="utf-8") == "first\\nsecond"
    assert first.read_text(encoding="utf-8") == "first"
    assert second.read_text(encoding="utf-8") == "second"


def test_service_rejects_duplicate_hardlink_inputs(tmp_path):
    first = tmp_path / "first.txt"
    second = tmp_path / "second.txt"
    first.write_text("same source", encoding="utf-8")
    link = getattr(os, "link", None)
    if link is None:
        pytest.skip("os.link is not available on this platform")

    try:
        link(first, second)
    except (OSError, NotImplementedError):
        pytest.skip("Hard links are not available in this environment")

    registry = EngineRegistry()
    registry.register(CopyTextEngine())

    with pytest.raises(ConversionError, match="same underlying file"):
        ConversionService(registry).convert(
            ConversionRequest(
                first,
                tmp_path / "output.md",
                additional_input_paths=(second,),
            )
        )


def test_service_rejects_output_aliasing_secondary_input(tmp_path):
    first = tmp_path / "first.txt"
    second = tmp_path / "second.txt"
    output_alias = tmp_path / "secondary-alias.md"
    first.write_text("first", encoding="utf-8")
    second.write_text("second", encoding="utf-8")
    link = getattr(os, "link", None)
    if link is None:
        pytest.skip("os.link is not available on this platform")

    try:
        link(second, output_alias)
    except (OSError, NotImplementedError):
        pytest.skip("Hard links are not available in this environment")

    registry = EngineRegistry()
    registry.register(CopyTextEngine())

    with pytest.raises(InvalidOutputPathError, match="input files"):
        ConversionService(registry).convert(
            ConversionRequest(
                first,
                output_alias,
                additional_input_paths=(second,),
            )
        )
