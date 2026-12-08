"""Evaluate a private OCR corpus against the bundled offline Tesseract runtime.

The script never uploads images, ground truth or OCR text. The JSON report stores
metrics and case identifiers only; recognized text is held in a private temporary
workspace and removed when the process exits.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath
from typing import Any

from app.diagnostics.ocr_quality import calculate_ocr_metrics
from app.engines.base import ConversionRequest
from app.engines.ocr import OCRConversionEngine, TesseractRuntime
from app.engines.registry import EngineRegistry
from app.services.conversion_service import ConversionService

MAX_MANIFEST_BYTES = 1024 * 1024
MAX_CASES = 100
MAX_TOTAL_INPUT_BYTES = 1024 * 1024 * 1024
MAX_GROUND_TRUTH_BYTES = 4 * 1024 * 1024
MAX_IMAGE_BYTES = 80 * 1024 * 1024
ALLOWED_IMAGE_FORMATS = {".bmp", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}
ALLOWED_LANGUAGES = {"eng", "mya", "eng+mya"}
ALLOWED_PSM = {1, 3, 4, 5, 6, 7, 11, 12, 13}
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_REPARSE_FLAG = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def _is_link_or_reparse(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & _REPARSE_FLAG
    )


def _real_directory(path: Path, label: str) -> Path:
    try:
        info = path.lstat()
    except OSError as exc:
        raise ValueError(f"{label} is unavailable") from exc
    if not stat.S_ISDIR(info.st_mode) or _is_link_or_reparse(info):
        raise ValueError(f"{label} must be a real directory, not a link")
    return path.resolve(strict=True)


def _safe_relative_file(root: Path, value: object, label: str) -> Path:
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        raise ValueError(f"{label} must be a safe relative path")
    relative = PurePosixPath(value)
    if relative.is_absolute() or any(
        part in {"", ".", ".."} for part in relative.parts
    ):
        raise ValueError(f"{label} must not contain absolute or traversal paths")

    current = root
    for index, part in enumerate(relative.parts):
        current = current / part
        try:
            info = current.lstat()
        except OSError as exc:
            raise ValueError(f"{label} does not exist") from exc
        if _is_link_or_reparse(info):
            raise ValueError(f"{label} contains a link or reparse point")
        is_last = index == len(relative.parts) - 1
        if is_last:
            if not stat.S_ISREG(info.st_mode):
                raise ValueError(f"{label} must resolve to a regular file")
        elif not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"{label} parent entries must be real directories")

    resolved = current.resolve(strict=True)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"{label} escapes the corpus directory") from exc
    return resolved


def load_manifest(manifest_path: Path) -> tuple[Path, dict[str, Any], list[dict[str, Any]]]:
    """Load and validate a bounded manifest and all referenced local files."""
    try:
        info = manifest_path.lstat()
    except OSError as exc:
        raise ValueError("OCR corpus manifest is unavailable") from exc
    if (
        not stat.S_ISREG(info.st_mode)
        or _is_link_or_reparse(info)
        or not 0 < info.st_size <= MAX_MANIFEST_BYTES
    ):
        raise ValueError("OCR corpus manifest must be a regular file under 1 MiB")

    raw = manifest_path.read_bytes()
    if len(raw) != info.st_size:
        raise ValueError("OCR corpus manifest changed while being read")
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("OCR corpus manifest must be valid UTF-8 JSON") from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise ValueError("OCR corpus manifest schema_version must be 1")
    if not isinstance(manifest.get("synthetic"), bool):
        raise ValueError("OCR corpus manifest must declare synthetic as a boolean")

    corpus_root = _real_directory(manifest_path.parent, "OCR corpus directory")
    cases = manifest.get("cases")
    if not isinstance(cases, list) or not 1 <= len(cases) <= MAX_CASES:
        raise ValueError(f"OCR corpus must contain between 1 and {MAX_CASES} cases")

    validated: list[dict[str, Any]] = []
    ids: set[str] = set()
    images: set[Path] = set()
    total_image_bytes = 0
    for index, raw_case in enumerate(cases, start=1):
        if not isinstance(raw_case, dict):
            raise ValueError(f"OCR corpus case {index} must be an object")
        case_id = raw_case.get("id")
        if not isinstance(case_id, str) or not _ID_RE.fullmatch(case_id):
            raise ValueError(f"OCR corpus case {index} has an invalid id")
        if case_id in ids:
            raise ValueError(f"OCR corpus contains duplicate case id: {case_id}")
        ids.add(case_id)

        image_path = _safe_relative_file(
            corpus_root, raw_case.get("image"), f"case {case_id} image"
        )
        ground_truth_path = _safe_relative_file(
            corpus_root,
            raw_case.get("ground_truth"),
            f"case {case_id} ground_truth",
        )
        if image_path.suffix.casefold() not in ALLOWED_IMAGE_FORMATS:
            raise ValueError(f"case {case_id} has an unsupported image extension")
        if image_path in images:
            raise ValueError("Each OCR corpus case must use a distinct image file")
        images.add(image_path)

        image_info = image_path.stat()
        if image_info.st_size <= 0 or image_info.st_size > MAX_IMAGE_BYTES:
            raise ValueError(f"case {case_id} image exceeds the 80 MiB limit")
        total_image_bytes += image_info.st_size
        if total_image_bytes > MAX_TOTAL_INPUT_BYTES:
            raise ValueError("OCR corpus image files exceed the 1 GiB total limit")

        ground_truth_info = ground_truth_path.stat()
        if not 0 < ground_truth_info.st_size <= MAX_GROUND_TRUTH_BYTES:
            raise ValueError(f"case {case_id} ground truth must be between 1 byte and 4 MiB")
        try:
            ground_truth = ground_truth_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ValueError(f"case {case_id} ground truth must be valid UTF-8") from exc
        if not ground_truth.strip():
            raise ValueError(f"case {case_id} ground truth must not be empty")

        language = raw_case.get("language")
        if language not in ALLOWED_LANGUAGES:
            raise ValueError(f"case {case_id} language must be eng, mya or eng+mya")
        psm = raw_case.get("psm", 11)
        if isinstance(psm, bool) or not isinstance(psm, int) or psm not in ALLOWED_PSM:
            raise ValueError(f"case {case_id} has an unsupported page segmentation mode")
        timeout = raw_case.get("timeout_seconds", 180)
        if isinstance(timeout, bool) or not isinstance(timeout, int) or not 5 <= timeout <= 300:
            raise ValueError(f"case {case_id} timeout_seconds must be between 5 and 300")

        validated.append({
            "id": case_id,
            "image": image_path,
            "ground_truth_path": ground_truth_path,
            "ground_truth": ground_truth,
            "language": language,
            "psm": psm,
            "timeout_seconds": timeout,
            "image_bytes": image_info.st_size,
        })

    if not manifest["synthetic"]:
        if manifest.get("consent_confirmed") is not True:
            raise ValueError(
                "A non-synthetic corpus must explicitly confirm consent_confirmed=true"
            )
        if manifest.get("data_classification") not in {"redacted", "sensitive_local"}:
            raise ValueError(
                "A non-synthetic corpus must declare data_classification as "
                "'redacted' or 'sensitive_local'"
            )
    return corpus_root, manifest, validated


def _write_report_exclusive(path: Path, report: dict[str, Any]) -> None:
    """Write a JSON report without overwriting an existing user file."""
    parent = _real_directory(path.parent, "OCR report directory")
    target = parent / path.name
    payload = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    descriptor = os.open(
        target,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) |
        getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            descriptor = -1
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def evaluate_corpus(
    manifest_path: Path,
    runtime_root: Path,
    report_path: Path,
) -> tuple[dict[str, Any], int]:
    """Run each local sample through the normal secure conversion service."""
    corpus_root, manifest, cases = load_manifest(manifest_path)
    runtime = TesseractRuntime.from_root(runtime_root)
    registry = EngineRegistry()
    registry.register(OCRConversionEngine(runtime=runtime))
    service = ConversionService(registry)

    results: list[dict[str, Any]] = []
    total_expected_characters = 0
    total_expected_words = 0
    total_character_errors = 0.0
    total_word_errors = 0.0
    total_elapsed = 0.0
    failures = 0

    with tempfile.TemporaryDirectory(prefix="iuc-ocr-evaluation-") as raw_workspace:
        workspace = Path(raw_workspace)
        for case in cases:
            output = workspace / f"{case['id']}.txt"
            started = time.monotonic()
            try:
                converted = service.convert(
                    ConversionRequest(
                        case["image"],
                        output,
                        options={
                            "languages": case["language"],
                            "psm": case["psm"],
                            "timeout_seconds": case["timeout_seconds"],
                        },
                    )
                )
                elapsed = time.monotonic() - started
                recognized = output.read_text(encoding="utf-8")
                metrics = calculate_ocr_metrics(case["ground_truth"], recognized)
                expected_characters = int(metrics["expected_characters"])
                expected_words = int(metrics["expected_words"])
                total_expected_characters += expected_characters
                total_expected_words += expected_words
                total_character_errors += int(metrics["character_edit_distance"])
                total_word_errors += int(metrics["word_edit_distance"])
                total_elapsed += elapsed
                results.append({
                    "id": case["id"],
                    "status": "passed",
                    "language": case["language"],
                    "psm": case["psm"],
                    "timeout_seconds": case["timeout_seconds"],
                    "image_bytes": case["image_bytes"],
                    "character_error_rate": metrics["character_error_rate"],
                    "word_error_rate": metrics["word_error_rate"],
                    "character_edit_distance": metrics["character_edit_distance"],
                    "word_edit_distance": metrics["word_edit_distance"],
                    "expected_characters": expected_characters,
                    "recognized_characters": int(metrics["recognized_characters"]),
                    "expected_words": expected_words,
                    "recognized_words": int(metrics["recognized_words"]),
                    "elapsed_seconds": round(elapsed, 3),
                    "output_bytes": converted.bytes_written,
                    "recognized_text_saved": False,
                })
            except Exception as exc:
                failures += 1
                results.append({
                    "id": case["id"],
                    "status": "failed",
                    "language": case["language"],
                    "psm": case["psm"],
                    "elapsed_seconds": round(time.monotonic() - started, 3),
                    "error_type": type(exc).__name__,
                    "recognized_text_saved": False,
                })

    passed = len(results) - failures
    report = {
        "schema_version": 1,
        "application": "Infinity Universal Converter",
        "corpus_name": str(manifest.get("name", "unnamed")),
        "synthetic": manifest["synthetic"],
        "data_classification": (
            "synthetic" if manifest["synthetic"] else manifest["data_classification"]
        ),
        "consent_confirmed": bool(manifest.get("consent_confirmed", False)),
        "runtime": {
            "version": runtime.manifest.get("version", "unknown"),
            "model_variants": runtime.manifest.get("model_variants", {}),
        },
        "case_count": len(results),
        "passed": passed,
        "failed": failures,
        "pooled_character_error_rate": (
            round(total_character_errors / total_expected_characters, 4)
            if total_expected_characters else None
        ),
        "pooled_word_error_rate": (
            round(total_word_errors / total_expected_words, 4)
            if total_expected_words else None
        ),
        "mean_case_elapsed_seconds": (
            round(total_elapsed / passed, 3) if passed else None
        ),
        "results": results,
        "privacy": {
            "source_images_uploaded": False,
            "ground_truth_uploaded": False,
            "recognized_text_in_report": False,
            "recognized_text_saved_in_report": False,
            "recognized_text_saved_in_private_temp": True,
            "recognized_text_persisted": False,
            "source_files_modified": False,
        },
        "acceptance_note": (
            "Metrics are diagnostic. A reviewer must confirm representative "
            "documents, transcription quality, reading order and PDF text-layer "
            "alignment before setting production acceptance thresholds."
        ),
    }
    _write_report_exclusive(report_path, report)
    return report, 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--ocr-runtime", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        report, exit_code = evaluate_corpus(
            args.manifest,
            args.ocr_runtime,
            args.report,
        )
    except Exception as exc:
        print(f"OCR evaluation could not start: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(
        f"OCR evaluation finished: {report['passed']}/{report['case_count']} passed; "
        f"{report['failed']} failed."
    )
    print(f"Diagnostic report: {args.report}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
