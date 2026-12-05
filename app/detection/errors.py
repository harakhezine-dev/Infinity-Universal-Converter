"""Errors raised by file detection."""

from app.core.errors import ApplicationError


class FileDetectionError(ApplicationError):
    """Base error for file detection failures."""


class FileAccessError(FileDetectionError):
    """Raised when a file cannot be accessed."""


class UnsupportedFileError(FileDetectionError):
    """Raised when a file format cannot be identified."""
