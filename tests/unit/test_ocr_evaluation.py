"""Private offline OCR corpus evaluation CLI tests."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.engines.base import BaseConversionEngine, ConversionResult
from scripts import evaluate_ocr_corpus


class _FixtureOCREngine(BaseConversionEngine):
    @property
    def engine_id(self):
        return "fixture-ocr"

    @property
    def name(self):
        return "Fixture OCR"

    @property
    def supported_input_formats(self):
        return frozenset({"png"})

    @property
    def supported_output_formats(self):
        return frozenset({"txt"})

    def convert(self, request):
        payload = request.input_path.read_bytes()
        request.output_path.write_bytes(payload)
        return ConversionResult(
            input_path=request.input_path,
            output_path=request.output_path,
            engine_id=self.engine_id,
            bytes_written=len(payload),
        )


def _create_corpus(root: Path, *, synthetic=True):
    root.mkdir()
    image = root / "page.png"
    truth = root / "page.txt"
    image.write_text("မြန်မာစာ စမ်းသပ်ချက်", encoding="utf-8")
    truth.write_text("မြန်မာစာ စမ်းသပ်ချက်", encoding="utf-8")
    manifest = {
        "schema_version": 1,
        "name": "local-private-test",
        "synthetic": synthetic,
        "cases": [{
            "id": "case-001",
            "image": "page.png",
            "ground_truth": "page.txt",
            "language": "mya",
            "psm": 11,
            "timeout_seconds": 30,
        }],
    }
    if not synthetic:
        manifest["consent_confirmed"] = True
        manifest["data_classification"] = "sensitive_local"
    path = root / "corpus.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return path


def test_corpus_loader_rejects_path_traversal(tmp_path):
    root = tmp_path / "corpus"
    manifest_path = _create_corpus(root)
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw["cases"][0]["image"] = "../outside.png"
    manifest_path.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(ValueError, match="relative path|traversal"):
        evaluate_ocr_corpus.load_manifest(manifest_path)


def test_corpus_loader_rejects_symlinked_source_file(tmp_path):
    root = tmp_path / "corpus"
    manifest_path = _create_corpus(root)
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"not a real image, source must not be followed")
    try:
        (root / "linked.png").symlink_to(outside)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlink creation is unavailable: {exc}")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw["cases"][0]["image"] = "linked.png"
    manifest_path.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(ValueError, match="link or reparse"):
        evaluate_ocr_corpus.load_manifest(manifest_path)


def test_non_synthetic_corpus_requires_explicit_consent_and_classification(tmp_path):
    root = tmp_path / "corpus"
    manifest_path = _create_corpus(root, synthetic=False)
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw.pop("consent_confirmed")
    manifest_path.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(ValueError, match="consent_confirmed"):
        evaluate_ocr_corpus.load_manifest(manifest_path)


def test_private_evaluation_report_contains_metrics_but_not_recognized_text(
    tmp_path, monkeypatch
):
    root = tmp_path / "corpus"
    manifest_path = _create_corpus(root)
    report_path = tmp_path / "evaluation.json"
    runtime_root = tmp_path / "runtime"
    runtime_root.mkdir()
    monkeypatch.setattr(
        evaluate_ocr_corpus.TesseractRuntime,
        "from_root",
        classmethod(lambda cls, path: SimpleNamespace(
            manifest={"version": "test", "model_variants": {"mya": "best"}}
        )),
    )
    monkeypatch.setattr(
        evaluate_ocr_corpus,
        "OCRConversionEngine",
        lambda runtime: _FixtureOCREngine(),
    )

    report, exit_code = evaluate_ocr_corpus.evaluate_corpus(
        manifest_path,
        runtime_root,
        report_path,
    )

    saved = report_path.read_text(encoding="utf-8")
    assert exit_code == 0
    assert report["passed"] == 1
    assert report["failed"] == 0
    assert report["pooled_character_error_rate"] == 0.0
    assert report["results"][0]["character_edit_distance"] == 0
    assert report["results"][0]["word_edit_distance"] == 0
    assert report["privacy"]["source_images_uploaded"] is False
    assert report["privacy"]["recognized_text_saved_in_report"] is False
    assert report["privacy"]["recognized_text_saved_in_private_temp"] is True
    assert report["privacy"]["recognized_text_persisted"] is False
    assert "မြန်မာစာ စမ်းသပ်ချက်" not in saved
    assert '"ground_truth":' not in saved
    with pytest.raises(FileExistsError):
        evaluate_ocr_corpus._write_report_exclusive(report_path, report)
