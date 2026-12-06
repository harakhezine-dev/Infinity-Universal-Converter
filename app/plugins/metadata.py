"""Validated metadata for registered plugins."""

from __future__ import annotations

import re
from dataclasses import dataclass

PLUGIN_API_VERSION = "1.0"

_PLUGIN_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_.-]*$")


@dataclass(frozen=True, slots=True)
class PluginMetadata:
    """Describes a plugin without importing or executing plugin code."""

    plugin_id: str
    name: str
    version: str
    api_version: str
    description: str = ""
    author: str = ""
    built_in: bool = False

    def __post_init__(self) -> None:
        plugin_id = self.plugin_id.strip().lower()

        if not _PLUGIN_ID_PATTERN.fullmatch(plugin_id):
            raise ValueError(f"Invalid plugin ID: {self.plugin_id!r}")

        for field_name in ("name", "version", "api_version"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} cannot be empty")

        if not isinstance(self.built_in, bool):
            raise ValueError("built_in must be a boolean")

        if not isinstance(self.description, str):
            raise ValueError("description must be a string")

        if not isinstance(self.author, str):
            raise ValueError("author must be a string")

        object.__setattr__(self, "plugin_id", plugin_id)
        object.__setattr__(self, "name", self.name.strip())
        object.__setattr__(self, "version", self.version.strip())
        object.__setattr__(self, "api_version", self.api_version.strip())
        object.__setattr__(self, "description", self.description.strip())
        object.__setattr__(self, "author", self.author.strip())
