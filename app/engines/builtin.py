"""Factory for the application's explicitly supported built-in engines."""

from __future__ import annotations

from app.engines.image import ImageConversionEngine
from app.engines.pdf import PdfConversionEngine
from app.engines.registry import EngineRegistry


def create_default_engine_registry() -> EngineRegistry:
    """Create a fresh registry containing the built-in image and PDF engines."""
    registry = EngineRegistry()
    registry.register(ImageConversionEngine())
    registry.register(PdfConversionEngine())
    return registry
