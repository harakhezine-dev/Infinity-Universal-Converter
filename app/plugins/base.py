"""Base interface implemented by trusted plugin objects."""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.plugins.metadata import PluginMetadata


class BasePlugin(ABC):
    """Explicit plugin contract.

    Constructing or registering a plugin does not initialize it.
    Initialization happens only through PluginRegistry.activate().
    """

    @property
    @abstractmethod
    def metadata(self) -> PluginMetadata:
        """Return immutable plugin metadata."""
        raise NotImplementedError

    @abstractmethod
    def initialize(self) -> None:
        """Initialize plugin resources when explicitly activated."""
        raise NotImplementedError

    @abstractmethod
    def shutdown(self) -> None:
        """Release plugin resources when explicitly deactivated."""
        raise NotImplementedError
