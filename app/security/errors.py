"""Errors raised by filesystem security validation."""

from app.core.errors import ApplicationError


class PathValidationError(ApplicationError):
    """Base filesystem path validation error."""


class InvalidInputFileError(PathValidationError):
    """Raised when an input file is invalid or inaccessible."""


class InvalidOutputPathError(PathValidationError):
    """Raised when an output path is unsafe or unusable."""


class FileSizeLimitError(InvalidInputFileError):
    """Raised when an input exceeds the configured size limit."""
