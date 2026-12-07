"""Factory for the application's explicitly supported built-in engines."""

from __future__ import annotations

from app.engines.image import ImageConversionEngine
from app.engines.office import OfficeConversionEngine
from app.engines.ocr import OCRConversionEngine, PdfOCRConversionEngine
from app.engines.pdf import PdfConversionEngine
from app.engines.registry import EngineRegistry
from app.engines.text import TextConversionEngine


def create_default_engine_registry() -> EngineRegistry:
    """Create a fresh registry containing the built-in image and PDF engines."""
    registry = EngineRegistry()
    registry.register(ImageConversionEngine())
    registry.register(OfficeConversionEngine())
    registry.register(OCRConversionEngine())
    registry.register(PdfOCRConversionEngine())
    registry.register(PdfConversionEngine())
    registry.register(TextConversionEngine())
    return registry
