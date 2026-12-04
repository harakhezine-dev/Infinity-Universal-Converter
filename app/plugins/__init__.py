"""Controlled plugin interfaces and registry."""

from app.plugins.base import BasePlugin
from app.plugins.metadata import PLUGIN_API_VERSION, PluginMetadata
from app.plugins.registry import PluginRegistry, PluginState

__all__ = [
    "BasePlugin",
    "PLUGIN_API_VERSION",
    "PluginMetadata",
    "PluginRegistry",
    "PluginState",
]
