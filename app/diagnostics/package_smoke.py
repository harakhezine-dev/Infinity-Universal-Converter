"""Runtime smoke checks executed by the frozen Windows application."""

from __future__ import annotations

import difflib
import json
import os
import sys
import tempfile
import time
import unicodedata
import traceback
import zipfile
from pathlib import Path

from app.diagnostics.ocr_quality import calculate_ocr_metrics


def _create_two_page_scan_pdf(image_path: Path, output_path: Path) -> None:
    """Create a genuine two-page image-only PDF from one deterministic scan."""
    from PIL import Image

    with Image.open(image_path) as source_image:
        first_page = source_image.convert("RGB")
    second_page = first_page.copy()
    try:
        first_page.save(
            output_path,
            format="PDF",
            resolution=150,
            save_all=True,
            append_images=[second_page],
        )
    finally:
        first_page.close()
        second_page.close()


def run() -> int:
    """Verify Qt, image conversion and PDFium from the packaged executable."""
    from PIL import Image, ImageDraw, ImageFont
    from PySide6.QtWidgets import QApplication
    from pypdf import PdfWriter

    from app.core.settings import AppSettings
    from app.engines.base import ConversionRequest
    from app.engines.builtin import create_default_engine_registry
    from app.engines.ocr import TesseractRuntime
    from app.services.conversion_service import ConversionService
    from app.ui.application import create_application
    from app.ui.fonts import load_bundled_fonts
    from app.ui.main_window import MainWindow

    application: QApplication | None = None
    window: MainWindow | None = None

    try:
        application = create_application(["IUC", "--smoke-test"])
        bundled_font_families = load_bundled_fonts(application)
        if set(bundled_font_families) != {"regular", "bold", "numbers"}:
            raise RuntimeError("The packaged Pyidaungsu font family is incomplete")
        if bundled_font_families["numbers"] != "Pyidaungsu Numbers":
            raise RuntimeError("The bundled Pyidaungsu Numbers font was not loaded")
        if application.windowIcon().isNull():
            raise RuntimeError("The bundled application icon could not be loaded")

        window = MainWindow(AppSettings())
        window.show()
        application.processEvents()

        with tempfile.TemporaryDirectory(prefix="iuc-package-smoke-") as temp:
            folder = Path(temp)

            image_source = folder / "source.png"
            image_output = folder / "converted.jpg"
            with Image.new("RGB", (8, 8), color=(12, 120, 210)) as image:
                image.save(image_source, format="PNG")

            service = ConversionService(create_default_engine_registry())
            image_result = service.convert(
                ConversionRequest(image_source, image_output)
            )
            if not image_output.is_file() or image_result.bytes_written <= 0:
                raise RuntimeError("Packaged raster conversion did not produce output")
            with Image.open(image_output) as converted:
                if converted.format != "JPEG" or converted.size != (8, 8):
                    raise RuntimeError("Packaged raster output failed verification")

            pdf_source = folder / "source.pdf"
            pdf_output = folder / "rendered.zip"
            writer = PdfWriter()
            writer.add_blank_page(width=72, height=72)
            with pdf_source.open("wb") as stream:
                writer.write(stream)

            pdf_result = service.convert(
                ConversionRequest(
                    pdf_source,
                    pdf_output,
                    options={"operation": "render", "dpi": 72},
                )
            )
            if not pdf_output.is_file() or pdf_result.bytes_written <= 0:
                raise RuntimeError("Packaged PDFium rendering did not produce output")
            with zipfile.ZipFile(pdf_output) as archive:
                if archive.testzip() is not None:
                    raise RuntimeError("Packaged PDF render ZIP failed CRC validation")
                if "page-0001.png" not in archive.namelist():
                    raise RuntimeError("Packaged PDF render ZIP is missing its first page")

            # DOCX structural text extraction verifies that the Office
            # engine is bundled and registered in the frozen application.
            docx_source = folder / "office-source.docx"
            docx_output = folder / "office-extracted.md"
            with zipfile.ZipFile(
                docx_source,
                "w",
                compression=zipfile.ZIP_DEFLATED,
            ) as package:
                package.writestr(
                    "[Content_Types].xml",
                    """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>""",
                )
                package.writestr(
                    "_rels/.rels",
                    """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rIdOffice" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>""",
                )
                package.writestr(
                    "word/document.xml",
                    """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body><w:p><w:r><w:t>IUC bundled DOCX extraction smoke test</w:t></w:r></w:p></w:body></w:document>""",
                )

            docx_result = service.convert(
                ConversionRequest(docx_source, docx_output)
            )
            if not docx_output.is_file() or docx_result.bytes_written <= 0:
                raise RuntimeError("Packaged DOCX extraction did not produce output")
            docx_text = docx_output.read_text(encoding="utf-8")
            if "IUC bundled DOCX extraction smoke test" not in docx_text:
                raise RuntimeError("Packaged DOCX extraction output failed verification")

            # XLSX-to-CSV verifies the workbook relationship, worksheet and
            # shared-string parser in the frozen runtime.
            xlsx_source = folder / "office-source.xlsx"
            xlsx_output = folder / "office-extracted.csv"
            with zipfile.ZipFile(
                xlsx_source,
                "w",
                compression=zipfile.ZIP_DEFLATED,
            ) as package:
                package.writestr(
                    "[Content_Types].xml",
                    """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
</Types>""",
                )
                package.writestr(
                    "_rels/.rels",
                    """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rIdOffice" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>""",
                )
                package.writestr(
                    "xl/workbook.xml",
                    """<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets><sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>""",
                )
                package.writestr(
                    "xl/_rels/workbook.xml.rels",
                    """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
<Relationship Id="rIdStrings" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>
</Relationships>""",
                )
                package.writestr(
                    "xl/worksheets/sheet1.xml",
                    """<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<sheetData>
<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>
<row r="2"><c r="A2" t="inlineStr"><is><t>Sugar</t></is></c><c r="B2"><v>42</v></c></row>
</sheetData></worksheet>""",
                )
                package.writestr(
                    "xl/sharedStrings.xml",
                    """<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<si><t>Item</t></si><si><t>Quantity</t></si></sst>""",
                )

            xlsx_result = service.convert(
                ConversionRequest(xlsx_source, xlsx_output)
            )
            if not xlsx_output.is_file() or xlsx_result.bytes_written <= 0:
                raise RuntimeError("Packaged XLSX extraction did not produce output")
            if xlsx_output.read_bytes() != b"Item,Quantity\r\nSugar,42\r\n":
                raise RuntimeError("Packaged XLSX CSV output failed verification")

                        # OCR runtime smoke test: verify the frozen binary can launch the
            # bundled engine and recognize a high-contrast English sample.
            ocr_source = folder / "ocr-source.png"
            ocr_output = folder / "ocr-result.txt"
            ocr_image = Image.new("RGB", (1800, 320), "white")
            ocr_draw = ImageDraw.Draw(ocr_image)
            font_path = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts" / "arial.ttf"
            try:
                ocr_font = ImageFont.truetype(str(font_path), 108)
            except OSError:
                ocr_font = ImageFont.load_default(size=96)
            ocr_draw.text(
                (60, 80),
                "INFINITY OCR TEST",
                fill="black",
                font=ocr_font,
                stroke_width=1,
            )
            ocr_image.save(ocr_source, format="PNG")
            ocr_image.close()

            ocr_result = service.convert(
                ConversionRequest(
                    ocr_source,
                    ocr_output,
                    options={
                        "operation": "ocr",
                        "languages": "eng",
                        "psm": 6,
                        "timeout_seconds": 180,
                    },
                )
            )
            if not ocr_output.is_file() or ocr_result.bytes_written <= 0:
                raise RuntimeError("Packaged OCR did not produce a text output")
            recognized = "".join(
                character
                for character in ocr_output.read_text(encoding="utf-8").upper()
                if character.isalnum()
            )
            if not all(token in recognized for token in ("INFINITY", "OCR", "TEST")):
                raise RuntimeError(
                    "Packaged English OCR failed recognition: "
                    + ocr_output.read_text(encoding="utf-8")[:300]
                )

            # The same raster source must also produce a searchable PDF.
            ocr_pdf_output = folder / "ocr-searchable.pdf"
            ocr_pdf_result = service.convert(
                ConversionRequest(
                    ocr_source,
                    ocr_pdf_output,
                    options={
                        "operation": "ocr",
                        "languages": "eng",
                        "psm": 6,
                        "timeout_seconds": 180,
                    },
                )
            )
            if not ocr_pdf_output.is_file() or ocr_pdf_result.bytes_written <= 0:
                raise RuntimeError("Packaged searchable-PDF OCR did not produce output")
            from pypdf import PdfReader
            ocr_pdf = PdfReader(ocr_pdf_output, strict=True)
            if len(ocr_pdf.pages) != 1:
                raise RuntimeError("Packaged searchable-PDF OCR returned an unexpected page count")
            searchable_text = "".join(
                character
                for character in ocr_pdf.pages[0].extract_text().upper()
                if character.isalnum()
            )
            if not all(token in searchable_text for token in ("INFINITY", "OCR", "TEST")):
                raise RuntimeError("Packaged searchable-PDF OCR text layer failed validation")

            # Run the Pyidaungsu/Numbers synthetic corpus through the frozen runtime.
            # The report is a measured baseline, not a claim of production OCR accuracy.
            frozen_root = Path(getattr(sys, "_MEIPASS", ""))
            reference_root = frozen_root / "ocr_reference"
            manifest_path = reference_root / "ground-truth.json"
            if not manifest_path.is_file():
                raise RuntimeError("Bundled Pyidaungsu OCR reference corpus is missing")
            reference_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            baseline_psms = {
                int(case["psm"]) for case in reference_manifest.get("cases", [])
            }
            if len(baseline_psms) != 1:
                raise RuntimeError("OCR reference corpus must define one consistent baseline PSM")
            baseline_psm = next(iter(baseline_psms))
            ocr_reference_report = {
                "corpus": reference_manifest.get("corpus"),
                "synthetic": reference_manifest.get("synthetic"),
                "baseline_psm": baseline_psm,
                "cases": [],
                "model_variants": TesseractRuntime.resolve().manifest.get("model_variants"),
                "bundled_fonts": bundled_font_families,
            }

            def normalize_ocr_comparison(value: str) -> str:
                normalized = unicodedata.normalize("NFC", value).casefold()
                return "".join(
                    character
                    for character in normalized
                    if character.isalnum()
                    or unicodedata.category(character) in {"Mn", "Mc"}
                )

            for case in reference_manifest.get("cases", []):
                source_image = reference_root / case["image"]
                if not source_image.is_file():
                    raise RuntimeError(
                        f"Bundled OCR reference image is missing: {case['image']}"
                    )
                case_output = folder / f"reference-{case['id']}.txt"
                case_started_at = time.perf_counter()
                case_result = service.convert(
                    ConversionRequest(
                        source_image,
                        case_output,
                        options={
                            "operation": "ocr",
                            "languages": case["language"],
                            "psm": int(case["psm"]),
                            "timeout_seconds": 180,
                        },
                    )
                )
                if not case_output.is_file() or case_result.bytes_written <= 0:
                    raise RuntimeError(
                        f"Packaged OCR reference case produced no output: {case['id']}"
                    )
                case_text = case_output.read_text(encoding="utf-8")
                case_elapsed = time.perf_counter() - case_started_at
                expected = normalize_ocr_comparison(case["ground_truth"])
                quality = calculate_ocr_metrics(case["ground_truth"], case_text)
                actual = normalize_ocr_comparison(case_text)
                similarity = difflib.SequenceMatcher(
                    None,
                    expected,
                    actual,
                    autojunk=False,
                ).ratio()
                has_myanmar = any("\u1000" <= character <= "\u109f" for character in case_text)
                case_report = {
                    "id": case["id"],
                    "language": case["language"],
                    "similarity": round(similarity, 4),
                    "character_error_rate": quality["character_error_rate"],
                    "word_error_rate": quality["word_error_rate"],
                    "seconds": round(case_elapsed, 2),
                    "expected_characters": len(expected),
                    "recognized_characters": len(actual),
                    "myanmar_script_detected": has_myanmar,
                    "recognized_text": case_text[:4000],
                }
                ocr_reference_report["cases"].append(case_report)
                print(
                    "Pyidaungsu OCR reference "
                    f"{case['id']}: similarity={similarity:.3f}, "
                    f"Myanmar={has_myanmar}, output_chars={len(actual)}"
                )
                if not actual:
                    raise RuntimeError(
                        f"Bundled OCR returned no readable text for {case['id']}"
                    )
                if case["language"] == "mya" and not has_myanmar:
                    raise RuntimeError(
                        f"Bundled Myanmar OCR did not emit Myanmar Unicode for {case['id']}"
                    )
                if case["id"] == "myanmar-numbers" and not any(
                    character.isdigit() for character in case_text
                ):
                    raise RuntimeError("Pyidaungsu Numbers OCR did not recognize any digits")
                if case["language"] == "eng+mya" and not any(
                    character.isascii() and character.isalpha() for character in case_text
                ):
                    raise RuntimeError("Mixed-language OCR did not recognize Latin text")

            # Benchmark layout modes across every synthetic document type.
            # PSM 6 is already measured in the primary pass above; only the
            # additional modes are executed here to avoid duplicate work.
            psm_benchmarks: dict[str, dict[str, dict[str, float | int | str]]] = {}
            for case, baseline in zip(
                reference_manifest.get("cases", []),
                ocr_reference_report["cases"],
            ):
                expected = normalize_ocr_comparison(case["ground_truth"])
                psm_benchmarks[case["id"]] = {
                    str(case["psm"]): {
                        "similarity": baseline["similarity"],
                        "character_error_rate": baseline["character_error_rate"],
                        "word_error_rate": baseline["word_error_rate"],
                        "seconds": baseline["seconds"],
                        "recognized_characters": baseline["recognized_characters"],
                        "recognized_text": baseline["recognized_text"],
                    }
                }
                for psm in (3, 4, 11):
                    if psm == int(case["psm"]):
                        continue
                    benchmark_output = folder / f"benchmark-{case['id']}-psm-{psm}.txt"
                    started_at = time.perf_counter()
                    benchmark_result = service.convert(
                        ConversionRequest(
                            reference_root / case["image"],
                            benchmark_output,
                            options={
                                "operation": "ocr",
                                "languages": case["language"],
                                "psm": psm,
                                "timeout_seconds": 180,
                            },
                        )
                    )
                    elapsed = time.perf_counter() - started_at
                    if not benchmark_output.is_file() or benchmark_result.bytes_written <= 0:
                        raise RuntimeError(
                            f"OCR PSM benchmark produced no output: {case['id']} / {psm}"
                        )
                    benchmark_text = benchmark_output.read_text(encoding="utf-8")
                    recognized = normalize_ocr_comparison(benchmark_text)
                    score = difflib.SequenceMatcher(
                        None,
                        expected,
                        recognized,
                        autojunk=False,
                    ).ratio()
                    quality = calculate_ocr_metrics(
                        case["ground_truth"],
                        benchmark_text,
                    )
                    psm_benchmarks[case["id"]][str(psm)] = {
                        "similarity": round(score, 4),
                        "character_error_rate": quality["character_error_rate"],
                        "word_error_rate": quality["word_error_rate"],
                        "seconds": round(elapsed, 2),
                        "recognized_characters": len(recognized),
                        "recognized_text": benchmark_text[:4000],
                    }
                best = min(
                    psm_benchmarks[case["id"]].items(),
                    key=lambda item: (
                        float(item[1]["character_error_rate"]),
                        float(item[1]["word_error_rate"]),
                    ),
                )
                psm_benchmarks[case["id"]]["synthetic_best_psm"] = {
                    "mode": int(best[0]),
                    "character_error_rate": best[1]["character_error_rate"],
                    "word_error_rate": best[1]["word_error_rate"],
                }
            ocr_reference_report["psm_benchmarks"] = psm_benchmarks
            case_scores = [
                float(case_report["similarity"])
                for case_report in ocr_reference_report["cases"]
            ]
            case_cers = [
                float(case_report["character_error_rate"])
                for case_report in ocr_reference_report["cases"]
            ]
            case_wers = [
                float(case_report["word_error_rate"])
                for case_report in ocr_reference_report["cases"]
            ]
            ocr_reference_report["mean_similarity"] = round(
                sum(case_scores) / len(case_scores),
                4,
            )
            ocr_reference_report["minimum_similarity"] = round(min(case_scores), 4)
            ocr_reference_report["mean_character_error_rate"] = round(
                sum(case_cers) / len(case_cers),
                4,
            )
            ocr_reference_report["mean_word_error_rate"] = round(
                sum(case_wers) / len(case_wers),
                4,
            )
            # Verify Myanmar OCR also produces a searchable PDF text layer.
            if not reference_manifest.get("cases"):
                raise RuntimeError("Pyidaungsu OCR reference corpus has no cases")
            first_reference = reference_manifest["cases"][0]
            myanmar_pdf_output = folder / "myanmar-searchable.pdf"
            myanmar_pdf_result = service.convert(
                ConversionRequest(
                    reference_root / first_reference["image"],
                    myanmar_pdf_output,
                    options={
                        "operation": "ocr",
                        "languages": "mya",
                        "psm": int(first_reference["psm"]),
                        "timeout_seconds": 180,
                    },
                )
            )
            if not myanmar_pdf_output.is_file() or myanmar_pdf_result.bytes_written <= 0:
                raise RuntimeError("Packaged Myanmar searchable-PDF OCR produced no output")
            from pypdf import PdfReader
            myanmar_pdf = PdfReader(myanmar_pdf_output, strict=True)
            if len(myanmar_pdf.pages) != 1:
                raise RuntimeError("Myanmar searchable PDF has an unexpected page count")
            myanmar_pdf_text = myanmar_pdf.pages[0].extract_text() or ""
            if not any("\u1000" <= character <= "\u109f" for character in myanmar_pdf_text):
                raise RuntimeError("Myanmar searchable PDF does not expose Myanmar Unicode text")
            ocr_reference_report["myanmar_searchable_pdf"] = {
                "pages": len(myanmar_pdf.pages),
                "myanmar_unicode_detected": True,
                "characters": len(myanmar_pdf_text),
            }

            # Render two copies of the same Pyidaungsu page into a genuine
            # two-page image-only PDF, then exercise PDF OCR page sequencing
            # and searchable text extraction in the frozen application.
            scanned_pdf = folder / "myanmar-scan.pdf"
            _create_two_page_scan_pdf(
                reference_root / first_reference["image"],
                scanned_pdf,
            )
            searchable_scanned_pdf = folder / "myanmar-pdf-ocr.pdf"
            scanned_result = service.convert(
                ConversionRequest(
                    scanned_pdf,
                    searchable_scanned_pdf,
                    options={
                        "operation": "ocr_pdf",
                        "languages": "mya",
                        "psm": int(first_reference["psm"]),
                        "dpi": 150,
                        "timeout_seconds": 180,
                    },
                )
            )
            if not searchable_scanned_pdf.is_file() or scanned_result.bytes_written <= 0:
                raise RuntimeError("Packaged multi-page PDF OCR produced no output")
            scanned_reader = PdfReader(searchable_scanned_pdf, strict=True)
            if len(scanned_reader.pages) != 2:
                raise RuntimeError("Packaged two-page PDF OCR returned an unexpected page count")
            scanned_page_texts = [
                page.extract_text() or "" for page in scanned_reader.pages
            ]
            page_unicode_flags = [
                any("\u1000" <= character <= "\u109f" for character in page_text)
                for page_text in scanned_page_texts
            ]
            if not all(page_unicode_flags):
                raise RuntimeError(
                    "Packaged two-page PDF OCR did not expose Myanmar Unicode text "
                    "on every page"
                )
            ocr_reference_report["multi_page_pdf_ocr"] = {
                "pages": len(scanned_reader.pages),
                "source_pages": 2,
                "output_pages": len(scanned_reader.pages),
                "pages_with_myanmar_unicode": sum(page_unicode_flags),
                "page_myanmar_unicode_flags": page_unicode_flags,
                "page_character_counts": [
                    len(page_text) for page_text in scanned_page_texts
                ],
            }
            report_path = Path(
                os.environ.get(
                    "IUC_OCR_REPORT",
                    str(Path(tempfile.gettempdir()) / "IUC-OCR-reference-report.json"),
                )
            )
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(
                json.dumps(ocr_reference_report, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            # AES-256-R5 verifies that the packaged cryptography provider is
            # available to pypdf and that PDFium can render the decrypted file.
            aes_pdf_source = folder / "aes-source.pdf"
            aes_pdf_output = folder / "aes-rendered.zip"
            aes_writer = PdfWriter()
            aes_writer.add_blank_page(width=72, height=72)
            aes_writer.encrypt(
                "iuc-smoke-password",
                algorithm="AES-256-R5",
            )
            with aes_pdf_source.open("wb") as stream:
                aes_writer.write(stream)

            aes_result = service.convert(
                ConversionRequest(
                    aes_pdf_source,
                    aes_pdf_output,
                    options={
                        "operation": "render",
                        "dpi": 72,
                        "password": "iuc-smoke-password",
                    },
                )
            )
            if not aes_pdf_output.is_file() or aes_result.bytes_written <= 0:
                raise RuntimeError("Packaged AES-encrypted PDF rendering produced no output")
            with zipfile.ZipFile(aes_pdf_output) as archive:
                if archive.testzip() is not None:
                    raise RuntimeError("Packaged AES PDF render ZIP failed CRC validation")
                if "page-0001.png" not in archive.namelist():
                    raise RuntimeError("Packaged AES PDF render ZIP is missing its first page")

        window.close()
        application.processEvents()
        return 0
    except Exception:
        error_path = Path(tempfile.gettempdir()) / "IUC-package-smoke-error.log"
        try:
            error_path.write_text(traceback.format_exc(), encoding="utf-8")
        except OSError:
            pass
        return 1
    finally:
        if window is not None:
            window.close()
        if application is not None:
            application.quit()
