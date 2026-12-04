from pathlib import Path

import pytest

from app.core.errors import DuplicateEngineError, UnsupportedConversionError
from app.engines.base import (
    BaseConversionEngine,
    ConversionRequest,
    ConversionResult,
)
from app.engines.registry import EngineRegistry


class FakeTextEngine(BaseConversionEngine):
    @property
    def engine_id(self):
        return "fake-text"

    @property
    def name(self):
        return "Fake text engine"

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
            input_path=request.input_path,
            output_path=request.output_path,
            engine_id=self.engine_id,
            bytes_written=request.output_path.stat().st_size,
        )


def test_registry_resolves_supported_conversion():
    registry = EngineRegistry()
    engine = FakeTextEngine()
    registry.register(engine)

    assert registry.find(".TXT", "MD") is engine


def test_registry_rejects_duplicate_engine_ids():
    registry = EngineRegistry()
    registry.register(FakeTextEngine())

    with pytest.raises(DuplicateEngineError):
        registry.register(FakeTextEngine())


def test_registry_reports_unsupported_conversion():
    with pytest.raises(UnsupportedConversionError):
        EngineRegistry().find("txt", "pdf")


def test_conversion_request_rejects_same_input_and_output(tmp_path):
    path = tmp_path / "same.txt"

    with pytest.raises(ValueError):
        ConversionRequest(input_path=path, output_path=Path(path))
