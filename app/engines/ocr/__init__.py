"""Offline OCR engine backed by the verified application runtime."""

from app.engines.ocr.conversion import OCRConversionEngine
from app.engines.ocr.runtime import TesseractRuntime

__all__ = ["OCRConversionEngine", "TesseractRuntime"]
