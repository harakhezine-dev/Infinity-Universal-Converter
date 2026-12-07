"""Deterministic OCR quality metrics for regression diagnostics.

WER tokenization is whitespace based and is therefore coarse for Myanmar
prose whose word boundaries are not consistently represented by spaces.
"""
from __future__ import annotations

import unicodedata


def normalize_ocr_metric_text(value: str) -> str:
    """Normalize Unicode and retain letters, numbers, marks and spaces."""
    normalized = unicodedata.normalize("NFC", value).casefold()
    output: list[str] = []
    pending_space = False
    for character in normalized:
        category = unicodedata.category(character)
        if character.isspace():
            pending_space = bool(output)
        elif character.isalnum() or category in {"Mn", "Mc"}:
            if pending_space:
                output.append(" ")
                pending_space = False
            output.append(character)
        else:
            pending_space = bool(output)
    return "".join(output).strip()


def edit_distance(source: str, target: str) -> int:
    """Return Levenshtein edit distance using O(min(n, m)) memory."""
    if source == target:
        return 0
    if len(source) < len(target):
        source, target = target, source
    if not target:
        return len(source)
    previous = list(range(len(target) + 1))
    for source_index, source_character in enumerate(source, start=1):
        current = [source_index]
        for target_index, target_character in enumerate(target, start=1):
            substitution = previous[target_index - 1] + (source_character != target_character)
            insertion = current[target_index - 1] + 1
            deletion = previous[target_index] + 1
            current.append(min(substitution, insertion, deletion))
        previous = current
    return previous[-1]


def _error_rate(expected: str, actual: str) -> float:
    if not expected:
        return 0.0 if not actual else 1.0
    return round(edit_distance(expected, actual) / len(expected), 4)


def calculate_ocr_metrics(expected: str, actual: str) -> dict[str, float | int]:
    """Calculate normalized CER/WER and their denominators for one OCR sample."""
    expected_text = normalize_ocr_metric_text(expected)
    actual_text = normalize_ocr_metric_text(actual)
    expected_words = expected_text.split()
    actual_words = actual_text.split()
    return {
        "character_error_rate": _error_rate(expected_text, actual_text),
        "word_error_rate": _error_rate("\n".join(expected_words), "\n".join(actual_words)),
        "expected_characters": len(expected_text),
        "recognized_characters": len(actual_text),
        "expected_words": len(expected_words),
        "recognized_words": len(actual_words),
    }
