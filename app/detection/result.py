"""Immutable file detection result."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DetectionResult:
    """Results from extension, MIME and signature inspection."""

    file_name: str
    extension_format: str | None
    signature_format: str | None
    mime_type: str | None
    format_id: str | None
    mismatch: bool
    verified_by_signature: bool
    warnings: tuple[str, ...] = ()
