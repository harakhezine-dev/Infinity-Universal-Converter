"""Deterministic OCR quality metrics for regression diagnostics.

WER tokenization is whitespace based and is therefore coarse for Myanmar
prose whose word boundaries are not consistently represented by spaces.
"""
from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from typing import TypeVar

_Token = TypeVar("_Token")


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


def _sequence_edit_distance(source: Sequence[_Token], target: Sequence[_Token]) -> int:
    """Return Levenshtein distance for tokens using O(min(n, m)) memory."""
    if source == target:
        return 0
    if len(source) < len(target):
        source, target = target, source
    if not target:
        return len(source)
    previous = list(range(len(target) + 1))
    for source_index, source_token in enumerate(source, start=1):
        current = [source_index]
        for target_index, target_token in enumerate(target, start=1):
            substitution = previous[target_index - 1] + (source_token != target_token)
            insertion = current[target_index - 1] + 1
            deletion = previous[target_index] + 1
            current.append(min(substitution, insertion, deletion))
        previous = current
    return previous[-1]


def edit_distance(source: str, target: str) -> int:
    """Return character-level Levenshtein edit distance."""
    return _sequence_edit_distance(source, target)


def _error_rate(distance: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0 if distance == 0 else 1.0
    return round(distance / denominator, 4)


def calculate_ocr_metrics(expected: str, actual: str) -> dict[str, float | int]:
    """Calculate normalized CER/WER and their denominators for one OCR sample."""
    expected_text = normalize_ocr_metric_text(expected)
    actual_text = normalize_ocr_metric_text(actual)
    expected_words = expected_text.split()
    actual_words = actual_text.split()
    character_distance = _sequence_edit_distance(expected_text, actual_text)
    word_distance = _sequence_edit_distance(expected_words, actual_words)
    return {
        "character_error_rate": _error_rate(
            character_distance,
            len(expected_text),
        ),
        "word_error_rate": _error_rate(
            word_distance,
            len(expected_words),
        ),
        "character_edit_distance": character_distance,
        "word_edit_distance": word_distance,
        "expected_characters": len(expected_text),
        "recognized_characters": len(actual_text),
        "expected_words": len(expected_words),
        "recognized_words": len(actual_words),
    }
