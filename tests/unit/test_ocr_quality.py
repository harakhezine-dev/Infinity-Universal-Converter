"""Unit tests for deterministic offline OCR quality metrics."""
from __future__ import annotations

from app.diagnostics.ocr_quality import (
    calculate_ocr_metrics,
    edit_distance,
    normalize_ocr_metric_text,
)


def test_edit_distance_uses_standard_levenshtein_costs():
    assert edit_distance("kitten", "sitting") == 3
    assert edit_distance("", "မြန်မာ") == len("မြန်မာ")
    assert edit_distance("စာတမ်း", "စာတမ်း") == 0


def test_normalization_is_unicode_aware_and_punctuation_insensitive():
    assert normalize_ocr_metric_text("မင်္ဂလာပါ၊ 123!") == normalize_ocr_metric_text("မင်္ဂလာပါ 123")
    assert normalize_ocr_metric_text("IUC/OCR-2026") == "iuc ocr 2026"


def test_identical_myanmar_and_mixed_text_has_zero_error():
    text = "မြန်မာ့မီးရထား Reference ၁၂၃.၄၅ MT"
    result = calculate_ocr_metrics(text, text)
    assert result["character_error_rate"] == 0.0
    assert result["word_error_rate"] == 0.0
    assert result["expected_characters"] == result["recognized_characters"]
    assert result["expected_words"] == result["recognized_words"]


def test_character_and_word_error_rates_use_their_correct_units():
    result = calculate_ocr_metrics("Railway Goods 123", "Railway Good 123 extra")
    assert result["character_error_rate"] > 0
    assert result["word_error_rate"] == 0.6667
    assert result["recognized_words"] == 4


def test_word_error_rate_counts_word_substitutions_not_character_edits():
    result = calculate_ocr_metrics("one two three", "one too three")
    assert result["word_error_rate"] == 0.3333


def test_empty_recognition_is_a_full_error_for_nonempty_ground_truth():
    result = calculate_ocr_metrics("မြန်မာ OCR", "")
    assert result["character_error_rate"] == 1.0
    assert result["word_error_rate"] == 1.0



def test_metrics_expose_exact_edit_distances_for_pooled_reporting():
    result = calculate_ocr_metrics("cat dog", "bat dogs")

    assert result["character_edit_distance"] == 2
    assert result["word_edit_distance"] == 2
