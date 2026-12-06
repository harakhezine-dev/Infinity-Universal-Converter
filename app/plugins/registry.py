"""Explicit plugin registration and controlled lifecycle management."""

from __future__ import annotations

from enum import Enum
from threading import RLock

from app.plugins.base import BasePlugin
from app.plugins.errors import (
    DuplicatePluginError,
    PluginCompatibilityError,
    PluginLifecycleError,
    PluginNotFoundError,
)
from app.plugins.metadata import PLUGIN_API_VERSION, PluginMetadata


class PluginState(str, Enum):
    REGISTERED = "registered"
    INITIALIZING = "initializing"
    ACTIVE = "active"
    SHUTTING_DOWN = "shutting_down"


class PluginRegistry:
    """Thread-safe plugin registry with serialized lifecycle transitions.

    Plugin callbacks execute outside the registry lock. Transitional states
    prevent conflicting operations while allowing callbacks to safely query
    the registry without holding its lock.
    """

    def __init__(self, api_version: str = PLUGIN_API_VERSION) -> None:
        if not isinstance(api_version, str) or not api_version.strip():
            raise ValueError("api_version cannot be empty")

        self._api_version = api_version.strip()
        self._plugins: dict[str, BasePlugin] = {}
        self._states: dict[str, PluginState] = {}
        self._lock = RLock()

    @property
    def api_version(self) -> str:
        return self._api_version

    def _get_locked(self, plugin_id: str) -> BasePlugin:
        try:
            return self._plugins[plugin_id]
        except KeyError as exc:
            raise PluginNotFoundError(
                f"Plugin not found: {plugin_id}"
            ) from exc

    def register(self, plugin: BasePlugin) -> None:
        """Register an existing plugin object without initializing it."""
        if not isinstance(plugin, BasePlugin):
            raise TypeError("plugin must implement BasePlugin")

        metadata = plugin.metadata
        if not isinstance(metadata, PluginMetadata):
            raise TypeError("plugin.metadata must be PluginMetadata")

        if metadata.api_version != self._api_version:
            raise PluginCompatibilityError(
                f"Plugin {metadata.plugin_id!r} requires API "
                f"{metadata.api_version}; supported API is {self._api_version}"
            )

        plugin_id = metadata.plugin_id

        with self._lock:
            if plugin_id in self._plugins:
                raise DuplicatePluginError(
                    f"Plugin already registered: {plugin_id}"
                )

            self._plugins[plugin_id] = plugin
            self._states[plugin_id] = PluginState.REGISTERED

    def get(self, plugin_id: str) -> BasePlugin:
        """Return a registered plugin by ID."""
        with self._lock:
            return self._get_locked(plugin_id)

    def all(self) -> tuple[BasePlugin, ...]:
        """Return a stable snapshot of registered plugins."""
        with self._lock:
            return tuple(self._plugins.values())

    def state(self, plugin_id: str) -> PluginState:
        """Return the current lifecycle state, including transitions."""
        with self._lock:
            if plugin_id not in self._states:
                raise PluginNotFoundError(
                    f"Plugin not found: {plugin_id}"
                )
            return self._states[plugin_id]

    def activate(self, plugin_id: str) -> None:
        """Initialize a registered plugin exactly once at a time."""
        with self._lock:
            plugin = self._get_locked(plugin_id)
            current = self._states[plugin_id]

            if current is PluginState.ACTIVE:
                raise PluginLifecycleError(
                    f"Plugin is already active: {plugin_id}"
                )

            if current is not PluginState.REGISTERED:
                raise PluginLifecycleError(
                    f"Plugin lifecycle transition is already in progress: "
                    f"{plugin_id} ({current.value})"
                )

            self._states[plugin_id] = PluginState.INITIALIZING

        try:
            plugin.initialize()
        except BaseException as exc:
            with self._lock:
                self._states[plugin_id] = PluginState.REGISTERED

            if isinstance(exc, Exception):
                raise PluginLifecycleError(
                    f"Plugin initialization failed: {plugin_id}"
                ) from exc
            raise

        with self._lock:
            self._states[plugin_id] = PluginState.ACTIVE

    def deactivate(self, plugin_id: str) -> None:
        """Shut down an active plugin exactly once at a time."""
        with self._lock:
            plugin = self._get_locked(plugin_id)
            current = self._states[plugin_id]

            if current is PluginState.REGISTERED:
                raise PluginLifecycleError(
                    f"Plugin is not active: {plugin_id}"
                )

            if current is not PluginState.ACTIVE:
                raise PluginLifecycleError(
                    f"Plugin lifecycle transition is already in progress: "
                    f"{plugin_id} ({current.value})"
                )

            self._states[plugin_id] = PluginState.SHUTTING_DOWN

        try:
            plugin.shutdown()
        except BaseException as exc:
            with self._lock:
                self._states[plugin_id] = PluginState.ACTIVE

            if isinstance(exc, Exception):
                raise PluginLifecycleError(
                    f"Plugin shutdown failed: {plugin_id}"
                ) from exc
            raise

        with self._lock:
            self._states[plugin_id] = PluginState.REGISTERED

    def unregister(self, plugin_id: str) -> None:
        """Remove a registered plugin that is not active or transitioning."""
        with self._lock:
            self._get_locked(plugin_id)
            current = self._states[plugin_id]

            if current is PluginState.ACTIVE:
                raise PluginLifecycleError(
                    f"Cannot unregister an active plugin: {plugin_id}"
                )

            if current is not PluginState.REGISTERED:
                raise PluginLifecycleError(
                    f"Cannot unregister during lifecycle transition: "
                    f"{plugin_id} ({current.value})"
                )

            del self._plugins[plugin_id]
            del self._states[plugin_id]
