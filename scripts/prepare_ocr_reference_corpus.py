"""Render deterministic OCR references using pinned official Pyidaungsu fonts.

The unmodified source TTF files generate the synthetic test corpus and are also
copied by the Windows packager into the application runtime with OFL notices.
Generated PNGs and ground truth are included only as packaging diagnostics.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QImage, QPainter, QFontMetricsF

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FONT_DIR = ROOT / "tests" / "assets" / "ocr" / "fonts"
DEFAULT_CORPUS = ROOT / "tests" / "assets" / "ocr" / "corpus.json"

FONT_GIT_BLOBS = {
    "Pyidaungsu-2.5.3_Regular.ttf": "fbea7504343083ae069bbb42f2b0e8b6d944534f",
    "Pyidaungsu-2.5.3_Bold.ttf": "87f2f157fcd5744727d2fc1855bdf0d8afc0799e",
    "Pyidaungsu-2.5.3_Numbers.ttf": "0057b0b0e23d7f2de69245aa67f312750bfa5731",
}

PAGE_WIDTH = 2550
PAGE_HEIGHT = 3200
MARGIN_X = 150
MAX_TEXT_WIDTH = PAGE_WIDTH - (MARGIN_X * 2)
BACKGROUND = QColor("#FFFFFF")
FOREGROUND = QColor("#151515")

# Keep the Qt application alive for the full Python process. Creating a local
# QGuiApplication inside generate_corpus() and releasing it on return can
# tear down Qt before later PySide6 GUI tests run in the same pytest process.
_QT_APPLICATION: QGuiApplication | None = None


def _git_blob_sha1(payload: bytes) -> str:
    header = f"blob {len(payload)}\0".encode("ascii")
    return hashlib.sha1(header + payload).hexdigest()


def _load_font(font_dir: Path, filename: str, expected_blob: str) -> tuple[int, str]:
    path = font_dir / filename
    info = path.lstat()
    if (
        not path.is_file()
        or path.is_symlink()
        or info.st_size <= 0
        or info.st_size > 5 * 1024 * 1024
    ):
        raise RuntimeError(f"Unsafe or invalid OCR reference font: {path}")
    payload = path.read_bytes()
    actual_blob = _git_blob_sha1(payload)
    if actual_blob != expected_blob:
        raise RuntimeError(
            f"OCR reference font hash mismatch for {filename}: "
            f"expected {expected_blob}, got {actual_blob}"
        )
    font_id = QFontDatabase.addApplicationFont(str(path))
    if font_id < 0:
        raise RuntimeError(f"Qt could not load the OCR reference font: {filename}")
    families = QFontDatabase.applicationFontFamilies(font_id)
    if not families:
        raise RuntimeError(f"OCR reference font has no family metadata: {filename}")
    return font_id, families[0]


def _font(family: str, pixel_size: int) -> QFont:
    font = QFont(family)
    font.setPixelSize(pixel_size)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


def _wrap(text: str, font: QFont) -> list[str]:
    metrics = QFontMetricsF(font)
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = current + " " + word
        if metrics.horizontalAdvance(candidate) <= MAX_TEXT_WIDTH:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def generate_corpus(
    font_dir: Path = DEFAULT_FONT_DIR,
    output_dir: Path = ROOT / "build" / "windows" / "ocr-reference",
    corpus_path: Path = DEFAULT_CORPUS,
) -> dict[str, Any]:
    global _QT_APPLICATION
    app = QGuiApplication.instance()
    if app is None:
        app = QGuiApplication([])
    _QT_APPLICATION = app
    if app is None:
        raise RuntimeError("Could not create a Qt application for OCR reference rendering")

    font_ids: list[int] = []
    try:
        families: dict[str, str] = {}
        for style, filename in (
            ("regular", "Pyidaungsu-2.5.3_Regular.ttf"),
            ("bold", "Pyidaungsu-2.5.3_Bold.ttf"),
            ("numbers", "Pyidaungsu-2.5.3_Numbers.ttf"),
        ):
            font_id, family = _load_font(
                font_dir,
                filename,
                FONT_GIT_BLOBS[filename],
            )
            font_ids.append(font_id)
            families[style] = family

        corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
        if corpus.get("schema_version") != 1 or not isinstance(corpus.get("cases"), list):
            raise RuntimeError("Unsupported OCR reference corpus schema")

        output_dir.mkdir(parents=True, exist_ok=True)
        generated: list[dict[str, Any]] = []
        for case in corpus["cases"]:
            case_id = case["id"]
            image = QImage(
                PAGE_WIDTH,
                PAGE_HEIGHT,
                QImage.Format.Format_ARGB32_Premultiplied,
            )
            image.fill(BACKGROUND)
            painter = QPainter(image)
            try:
                painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
                painter.setPen(FOREGROUND)
                y = 170
                expected_lines: list[str] = []
                for block in case["blocks"]:
                    style = block["style"]
                    if style not in families:
                        raise RuntimeError(f"Unknown OCR reference font style: {style}")
                    pixel_size = {"bold": 92, "regular": 68, "numbers": 68}[style]
                    font = _font(families[style], pixel_size)
                    painter.setFont(font)
                    metrics = QFontMetricsF(font)
                    for line in _wrap(block["text"], font):
                        baseline = y + int(metrics.ascent())
                        if baseline + int(metrics.descent()) >= PAGE_HEIGHT - 80:
                            raise RuntimeError(
                                f"OCR reference page {case_id!r} exceeded its safe canvas"
                            )
                        painter.drawText(QPointF(MARGIN_X, baseline), line)
                        y = baseline + int(metrics.descent()) + (34 if style == "bold" else 24)
                    expected_lines.append(block["text"])
            finally:
                painter.end()

            image_path = output_dir / f"{case_id}.png"
            if not image.save(str(image_path), "PNG"):
                raise RuntimeError(f"Could not save OCR reference image: {image_path}")
            ground_truth = "\n".join(expected_lines)
            truth_path = output_dir / f"{case_id}.gt.txt"
            truth_path.write_text(ground_truth + "\n", encoding="utf-8")
            generated.append({
                "id": case_id,
                "image": image_path.name,
                "ground_truth_file": truth_path.name,
                "ground_truth": ground_truth,
                "language": case["language"],
                "psm": case["psm"],
            })

        manifest = {
            "schema_version": 1,
            "corpus": corpus["name"],
            "synthetic": True,
            "font_families": families,
            "font_git_blobs": FONT_GIT_BLOBS,
            "cases": generated,
        }
        manifest_path = output_dir / "ground-truth.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return manifest
    finally:
        for font_id in font_ids:
            QFontDatabase.removeApplicationFont(font_id)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font-dir", type=Path, default=DEFAULT_FONT_DIR)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "build" / "windows" / "ocr-reference",
    )
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    args = parser.parse_args()
    manifest = generate_corpus(args.font_dir, args.output_dir, args.corpus)
    print(
        f"Generated {len(manifest['cases'])} Pyidaungsu OCR reference images "
        f"in {args.output_dir}"
    )
    for case in manifest["cases"]:
        print(f"  {case['id']}: {case['language']} / PSM {case['psm']}")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    raise SystemExit(main())
