"""Explicit registry for conversion engines."""

from __future__ import annotations

from app.core.errors import (
    AmbiguousEngineError,
    DuplicateEngineError,
    UnsupportedConversionError,
)
from app.engines.base import BaseConversionEngine, normalize_format


class EngineRegistry:
    """Register engines and resolve exactly one engine for a format pair."""

    def __init__(self) -> None:
        self._engines: dict[str, BaseConversionEngine] = {}

    def register(self, engine: BaseConversionEngine) -> None:
        engine_id = engine.engine_id.strip()
        if not engine_id:
            raise ValueError("Engine ID cannot be empty")
        if engine_id in self._engines:
            raise DuplicateEngineError(f"Engine already registered: {engine_id}")
        self._engines[engine_id] = engine

    def get(self, engine_id: str) -> BaseConversionEngine:
        try:
            return self._engines[engine_id]
        except KeyError as exc:
            raise UnsupportedConversionError(f"Unknown engine: {engine_id}") from exc

    def all(self) -> tuple[BaseConversionEngine, ...]:
        return tuple(self._engines.values())

    def find(self, input_format: str, output_format: str) -> BaseConversionEngine:
        source = normalize_format(input_format)
        target = normalize_format(output_format)
        matches = [
            engine
            for engine in self._engines.values()
            if engine.can_convert(source, target)
        ]
        if not matches:
            raise UnsupportedConversionError(
                f"No engine supports {source} to {target} conversion"
            )
        if len(matches) > 1:
            engine_ids = ", ".join(engine.engine_id for engine in matches)
            raise AmbiguousEngineError(
                f"Multiple engines support {source} to {target}: {engine_ids}"
            )
        return matches[0]
