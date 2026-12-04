"""Explicit plugin registration and controlled lifecycle management."""

from __future__ import annotations

from enum import Enum

from app.plugins.base import BasePlugin
from app.plugins.errors import (
    DuplicatePluginError,
    PluginCompatibilityError,
    PluginLifecycleError,
    PluginNotFoundError,
)
from app.plugins.metadata import PLUGIN_API_VERSION


class PluginState(str, Enum):
    REGISTERED = "registered"
    ACTIVE = "active"


class PluginRegistry:
    """Manage trusted plugin objects without automatic discovery or imports."""

    def __init__(self, api_version: str = PLUGIN_API_VERSION) -> None:
        if not isinstance(api_version, str) or not api_version.strip():
            raise ValueError("api_version cannot be empty")

        self._api_version = api_version.strip()
        self._plugins: dict[str, BasePlugin] = {}
        self._states: dict[str, PluginState] = {}

    @property
    def api_version(self) -> str:
        return self._api_version

    def register(self, plugin: BasePlugin) -> None:
        """Register an existing plugin object without initializing it."""
        if not isinstance(plugin, BasePlugin):
            raise TypeError("plugin must implement BasePlugin")

        metadata = plugin.metadata

        if metadata.api_version != self._api_version:
            raise PluginCompatibilityError(
                f"Plugin {metadata.plugin_id!r} requires API "
                f"{metadata.api_version}; supported API is {self._api_version}"
            )

        plugin_id = metadata.plugin_id

        if plugin_id in self._plugins:
            raise DuplicatePluginError(
                f"Plugin already registered: {plugin_id}"
            )

        self._plugins[plugin_id] = plugin
        self._states[plugin_id] = PluginState.REGISTERED

    def get(self, plugin_id: str) -> BasePlugin:
        """Return a registered plugin by ID."""
        try:
            return self._plugins[plugin_id]
        except KeyError as exc:
            raise PluginNotFoundError(
                f"Plugin not found: {plugin_id}"
            ) from exc

    def all(self) -> tuple[BasePlugin, ...]:
        """Return a stable snapshot of registered plugins."""
        return tuple(self._plugins.values())

    def state(self, plugin_id: str) -> PluginState:
        """Return the lifecycle state of a registered plugin."""
        if plugin_id not in self._states:
            raise PluginNotFoundError(f"Plugin not found: {plugin_id}")
        return self._states[plugin_id]

    def activate(self, plugin_id: str) -> None:
        """Explicitly initialize a registered plugin."""
        plugin = self.get(plugin_id)

        if self._states[plugin_id] is PluginState.ACTIVE:
            raise PluginLifecycleError(
                f"Plugin is already active: {plugin_id}"
            )

        try:
            plugin.initialize()
        except Exception as exc:
            raise PluginLifecycleError(
                f"Plugin initialization failed: {plugin_id}"
            ) from exc

        self._states[plugin_id] = PluginState.ACTIVE

    def deactivate(self, plugin_id: str) -> None:
        """Explicitly shut down an active plugin."""
        plugin = self.get(plugin_id)

        if self._states[plugin_id] is not PluginState.ACTIVE:
            raise PluginLifecycleError(
                f"Plugin is not active: {plugin_id}"
            )

        try:
            plugin.shutdown()
        except Exception as exc:
            raise PluginLifecycleError(
                f"Plugin shutdown failed: {plugin_id}"
            ) from exc

        self._states[plugin_id] = PluginState.REGISTERED

    def unregister(self, plugin_id: str) -> None:
        """Remove a registered plugin; active plugins must be deactivated first."""
        self.get(plugin_id)

        if self._states[plugin_id] is PluginState.ACTIVE:
            raise PluginLifecycleError(
                f"Cannot unregister an active plugin: {plugin_id}"
            )

        del self._plugins[plugin_id]
        del self._states[plugin_id]
