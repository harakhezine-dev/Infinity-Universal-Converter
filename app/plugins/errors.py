"""Errors raised by the plugin subsystem."""

from app.core.errors import ApplicationError


class PluginError(ApplicationError):
    """Base class for plugin-related failures."""


class DuplicatePluginError(PluginError):
    """Raised when a plugin ID is already registered."""


class PluginNotFoundError(PluginError):
    """Raised when a plugin cannot be found."""


class PluginCompatibilityError(PluginError):
    """Raised when a plugin requires an unsupported API version."""


class PluginLifecycleError(PluginError):
    """Raised when a plugin lifecycle operation fails."""
