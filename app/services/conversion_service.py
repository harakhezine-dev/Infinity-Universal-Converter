"""Conversion orchestration independent from the user interface."""

from __future__ import annotations

from app.core.errors import ConversionError, OutputExistsError
from app.engines.base import ConversionRequest, ConversionResult
from app.engines.registry import EngineRegistry


class ConversionService:
    """Validate requests, select an engine, and verify its output."""

    def __init__(self, registry: EngineRegistry) -> None:
        self._registry = registry

    def convert(self, request: ConversionRequest) -> ConversionResult:
        if not request.input_path.exists() or not request.input_path.is_file():
            raise ConversionError(f"Input file does not exist: {request.input_path}")
        if request.output_path.exists() and not request.overwrite:
            raise OutputExistsError(f"Output file already exists: {request.output_path}")

        engine = self._registry.find(request.input_format, request.output_format)
        try:
            request.output_path.parent.mkdir(parents=True, exist_ok=True)
            result = engine.convert(request)
        except ConversionError:
            raise
        except Exception as exc:
            raise ConversionError(
                f"Conversion failed using engine: {engine.engine_id}"
            ) from exc

        if result.input_path.resolve(strict=False) != request.input_path.resolve(strict=False):
            raise ConversionError("Engine returned a result for a different input file")
        if result.output_path.resolve(strict=False) != request.output_path.resolve(strict=False):
            raise ConversionError("Engine wrote to an unexpected output path")
        if not result.output_path.is_file():
            raise ConversionError(
                f"Engine reported success but output is missing: {result.output_path}"
            )
        return result
