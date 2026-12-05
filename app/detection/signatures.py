"""Known file signatures (magic bytes).

These signatures identify containers or file formats, not file safety.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FileSignature:
    format_id: str
    offset: int
    magic: bytes


SIGNATURES = (
    FileSignature("pdf", 0, b"%PDF-"),
    FileSignature("png", 0, b"\x89PNG\r\n\x1a\n"),
    FileSignature("jpeg", 0, b"\xff\xd8\xff"),
    FileSignature("gif", 0, b"GIF87a"),
    FileSignature("gif", 0, b"GIF89a"),
    FileSignature("tiff", 0, b"II*\x00"),
    FileSignature("tiff", 0, b"MM\x00*"),
    FileSignature("bmp", 0, b"BM"),
    FileSignature("zip", 0, b"PK\x03\x04"),
    FileSignature("zip", 0, b"PK\x05\x06"),
    FileSignature("zip", 0, b"PK\x07\x08"),
    FileSignature("ole", 0, b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"),
    FileSignature("webp", 8, b"WEBP"),
    FileSignature("wav", 8, b"WAVE"),
)


def detect_signature(data: bytes) -> str | None:
    """Identify a format from a bounded byte prefix."""
    for signature in SIGNATURES:
        start = signature.offset
        end = start + len(signature.magic)

        if len(data) >= end and data[start:end] == signature.magic:
            return signature.format_id

    # MP3 files may begin with an ID3 tag.
    if data.startswith(b"ID3"):
        return "mp3"

    # MPEG audio frame sync.
    if len(data) >= 2 and data[0] == 0xFF:
        if data[1] & 0xE0 == 0xE0:
            return "mp3"

    return None
