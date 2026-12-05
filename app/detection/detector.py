"""Offline file format detection."""

from __future__ import annotations

import mimetypes
from pathlib import Path

from app.detection.errors import FileAccessError
from app.detection.result import DetectionResult
from app.detection.signatures import detect_signature


EXTENSION_FORMATS = {
    ".pdf": "pdf",
    ".png": "png",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".gif": "gif",
    ".tif": "tiff",
    ".tiff": "tiff",
    ".bmp": "bmp",
    ".webp": "webp",
    ".wav": "wav",
    ".mp3": "mp3",
    ".zip": "zip",
    ".doc": "ole",
    ".xls": "ole",
    ".ppt": "ole",
    ".docx": "zip",
    ".xlsx": "zip",
    ".pptx": "zip",
    ".odt": "zip",
    ".ods": "zip",
    ".odp": "zip",
}

# These formats use ZIP as their outer container.
# A ZIP signature does not verify the internal document structure.
CONTAINER_EXTENSIONS = {
    ".docx",
    ".xlsx",
    ".pptx",
    ".odt",
    ".ods",
    ".odp",
}

MAX_SIGNATURE_BYTES = 64


class FileDetector:
    """Detect file formats without modifying source files."""

    def __init__(self, signature_bytes: int = MAX_SIGNATURE_BYTES) -> None:
        if (
            isinstance(signature_bytes, bool)
            or not isinstance(signature_bytes, int)
            or signature_bytes < MAX_SIGNATURE_BYTES
        ):
            raise ValueError(
                f"signature_bytes must be an integer >= {MAX_SIGNATURE_BYTES}"
            )

        self._signature_bytes = signature_bytes

    def detect(self, path: Path | str) -> DetectionResult:
        """Inspect a file's extension, MIME type and signature."""
        file_path = Path(path)

        try:
            if not file_path.is_file():
                raise FileAccessError(
                    f"Not a regular file: {file_path}"
                )

            with file_path.open("rb") as stream:
                prefix = stream.read(self._signature_bytes)

        except FileAccessError:
            raise
        except OSError as exc:
            raise FileAccessError(
                f"Cannot read file: {file_path}"
            ) from exc

        extension = file_path.suffix.lower()
        extension_format = EXTENSION_FORMATS.get(extension)
        signature_format = detect_signature(prefix)

        mime_type, _ = mimetypes.guess_type(
            file_path.name,
            strict=False,
        )

        warnings: list[str] = []
        mismatch = False

        # ZIP signatures only identify the outer container.
        # They do not validate Office/OpenDocument internal structures.
        if (
            signature_format == "zip"
            and extension in CONTAINER_EXTENSIONS
        ):
            warnings.append(
                "ZIP container detected; internal document structure "
                "has not been verified"
            )

        elif signature_format and extension_format:
            if signature_format != extension_format:
                mismatch = True
                warnings.append(
                    "File signature does not match its extension"
                )

        elif signature_format and not extension_format:
            warnings.append(
                "Signature recognized but extension is not in the "
                "built-in format map"
            )

        elif extension_format and not signature_format:
            warnings.append(
                "Extension recognized but file signature is unverified"
            )

        else:
            warnings.append("File format could not be identified")

        # Prefer the signature when it is recognized.
        # For ZIP-based office formats, retain the extension's semantic
        # format as a candidate, but do not claim internal verification.
        if (
            signature_format == "zip"
            and extension in CONTAINER_EXTENSIONS
        ):
            format_id = extension_format
        else:
            format_id = signature_format or extension_format

        return DetectionResult(
            file_name=file_path.name,
            extension_format=extension_format,
            signature_format=signature_format,
            mime_type=mime_type,
            format_id=format_id,
            mismatch=mismatch,
            verified_by_signature=(
                signature_format is not None
                and not (
                    signature_format == "zip"
                    and extension in CONTAINER_EXTENSIONS
                )
                and not mismatch
            ),
            warnings=tuple(warnings),
        )
