"""Offline file detection API."""

from app.detection.detector import FileDetector
from app.detection.errors import (
    FileAccessError,
    FileDetectionError,
    UnsupportedFileError,
)
from app.detection.result import DetectionResult

__all__ = [
    "DetectionResult",
    "FileAccessError",
    "FileDetectionError",
    "FileDetector",
    "UnsupportedFileError",
]
