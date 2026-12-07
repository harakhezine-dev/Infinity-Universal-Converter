"""Offline OCR engines backed by the verified application runtime."""

from app.engines.ocr.conversion import OCRConversionEngine
from app.engines.ocr.pdf_conversion import PdfOCRConversionEngine
from app.engines.ocr.runtime import TesseractRuntime

__all__ = [
    "OCRConversionEngine",
    "PdfOCRConversionEngine",
    "TesseractRuntime",
]
