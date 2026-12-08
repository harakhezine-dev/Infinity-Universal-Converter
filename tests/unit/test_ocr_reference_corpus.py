"""Reference rendering tests using the exact Pyidaungsu test fonts."""
from __future__ import annotations

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("PIL")

from PIL import Image

from scripts.prepare_ocr_reference_corpus import (
    DEFAULT_CORPUS,
    DEFAULT_FONT_DIR,
    FONT_GIT_BLOBS,
    generate_corpus,
)


def test_pyidaungsu_test_fonts_match_pinned_upstream_objects():
    from scripts.prepare_ocr_reference_corpus import _git_blob_sha1

    for filename, expected in FONT_GIT_BLOBS.items():
        payload = (DEFAULT_FONT_DIR / filename).read_bytes()
        assert _git_blob_sha1(payload) == expected


def test_generates_synthetic_myanmar_office_reference_images(tmp_path):
    output = tmp_path / "reference"
    manifest = generate_corpus(output_dir=output)

    assert manifest["synthetic"] is True
    assert len(manifest["cases"]) == 5
    assert set(manifest["font_families"]) == {"regular", "bold", "numbers"}
    for case in manifest["cases"]:
        image_path = output / case["image"]
        truth_path = output / case["ground_truth_file"]
        assert image_path.is_file()
        assert truth_path.is_file()
        assert any("\u1000" <= character <= "\u109f" for character in case["ground_truth"])
        with Image.open(image_path) as image:
            assert image.format == "PNG"
            assert image.width >= 2400
            assert image.height >= 1400
            assert image.convert("L").getextrema()[0] < 255
    saved = json.loads((output / "ground-truth.json").read_text(encoding="utf-8"))
    assert [item["id"] for item in saved["cases"]] == [
        "myanmar-office-letter",
        "myanmar-numbers",
        "mixed-myanmar-english",
        "wagon-application",
        "goods-statistics",
    ]


def test_reference_corpus_uses_the_current_provisional_psm_11_baseline():
    corpus = json.loads(DEFAULT_CORPUS.read_text(encoding="utf-8"))
    assert len(corpus["cases"]) == 5
    assert {case["psm"] for case in corpus["cases"]} == {11}
