"""Application-level exceptions used across the core modules."""


class ApplicationError(Exception):
    """Base class for errors that can be presented safely to the user."""


class SettingsError(ApplicationError):
    """Raised when application settings cannot be read or written."""


class ConversionError(ApplicationError):
    """Base class for conversion failures."""


class UnsupportedConversionError(ConversionError):
    """Raised when no registered engine supports a requested conversion."""


class AmbiguousEngineError(ConversionError):
    """Raised when multiple registered engines support the same conversion."""


class DuplicateEngineError(ApplicationError):
    """Raised when an engine identifier is registered more than once."""


class OutputExistsError(ConversionError):
    """Raised when an output file exists and overwrite was not requested."""
