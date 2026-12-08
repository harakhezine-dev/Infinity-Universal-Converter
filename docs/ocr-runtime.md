# Offline OCR Runtime

## Scope

The application provides offline image OCR and existing-PDF OCR:

- Image inputs: PNG, JPEG, WEBP, BMP and TIFF.
- Image outputs: UTF-8 TXT or one-page searchable PDF.
- PDF input/output: selected pages from a PDF are rasterized by PDFium, OCRed
  by Tesseract and rebuilt as a searchable PDF.
- OCR languages: English (`eng`), Myanmar (`mya`) or both (`eng+mya`).
- Tesseract page segmentation modes: 1, 3, 4, 5, 6, 7, 11, 12 and 13.
  Modes 1 and 12 use the bundled OSD orientation model.

The installed application must not download executables, language models or
runtime components.

## Pinned Windows x64 build inputs

The Windows packaging builder is `scripts/build_ocr_runtime.ps1`.

- Tesseract: 5.5.5, source commit
  `4292f6890aa86ef64eba32090358f40f69dd6d28`.
- vcpkg: verified source commit
  `20653a81e106e32feb6db2eeb114e13926e1845f`.
- vcpkg triplet: `x64-windows-static`.
- Leptonica: static library linkage and static MSVC CRT.
- Tesseract: `WIN32_MT_BUILD=ON`, selecting the static MSVC CRT.
- English model: `tessdata_fast`, commit
  `87416418657359cb625c412a48b6e1d6d41c29bd`, Git blob
  `bbef4675053b5b468cdb477053e28b1c698ba08e`.
- Myanmar model: `tessdata_best`, commit
  `e12c65a915945e4c28e237a9b52bc4a8f39a0cec`, Git blob
  `4adbb96ab500fb339f988de33eb8bb5717e8e6a6`.
- Orientation model: `osd` from `tessdata_fast`, commit
  `87416418657359cb625c412a48b6e1d6d41c29bd`, Git blob
  `527457ca8f8fe1fda7c2f88bce3c0e4be12be9d0`.

The English model uses the fast variant while Myanmar uses the best variant
because Myanmar office-document recognition is the primary accuracy target.
The OSD model supports orientation-aware page segmentation. The build fetches
only the pinned language files and license files from each data repository,
then verifies each Git blob identifier before copying it.

The native build checks Tesseract's version and confirms that `eng`, `mya`
and `osd` are loadable. It copies Tesseract's `configs` and `tessconfigs`
directories into the bundled `tessdata` tree. `configs/pdf` is required for
searchable-PDF output and `configs/txt` for text output.

The build inspects `tesseract.exe` with `dumpbin /DEPENDENTS` and fails if
the executable still imports a separately installed MSVC CRT or Leptonica
DLL. This prevents reliance on a machine-wide Visual C++ Redistributable or a
manually installed Leptonica runtime.

## Runtime inventory and integrity

The build produces `build/windows/ocr-runtime/runtime-manifest.json`. It
contains pinned source revisions, the static vcpkg triplet, supported and
auxiliary languages, model variants, and SHA-256 plus file size for every
runtime file. The application checks the manifest version/architecture,
approved model variants, exact file set, required language/config files and
every recorded hash before launching Tesseract. Unexpected files, missing
files, links/reparse points, special files and hash mismatches fail closed.

The PyInstaller package maps the directory to `_MEIPASS/ocr_runtime`. The
installer and portable bundle include the complete directory, including
configuration files, integrity manifest and license notices. A second
application-level `iuc-runtime-manifest.json` inventories every frozen
runtime file, including native libraries, and is verified after installation.

## Myanmar font runtime

The Windows packaging step copies the unmodified Pyidaungsu 2.5.3 Regular,
Bold and Numbers fonts from `tests/assets/ocr/fonts` into
`build/windows/runtime-fonts`. The source Git blob IDs and SHA-256 digests
are pinned in `scripts/prepare_windows_package.py`; the generated
`runtime-font-manifest.json` records font family, style, size and hashes.

PyInstaller maps these files to `_MEIPASS/fonts`. The Qt application loads
them with `QFontDatabase.addApplicationFont` and validates their SHA-256
hashes and font-family metadata before use. Registration is process-local:
the installer does not write to the Windows system font directory or font
registry. If a required packaged font is missing or modified, the loader
fails closed and logs a diagnostic; it does not silently claim the bundled
Myanmar font set is available.

The exact OFL 1.1 text, MCF attribution/trademark references and font notices
are copied into the packaged `_licenses/Pyidaungsu` directory. This record
documents the selected font license, not final legal clearance for the
application's full dependency bundle.

## Process and input safety

- The conversion service provides a private input snapshot; image OCR makes
  an additional private copy and validates the image signature.
- Image OCR limits: 80 MiB input, 40 million pixels, 16 MiB text output or
  128 MiB searchable-PDF output; process timeout 5–300 seconds.
- PDF OCR limits: 500 MiB input, at most 100 selected pages, 72–300 DPI,
  40 million pixels per page, 150 million pixels total, 512 MiB output and
  30 minutes total processing time.
- PDF passwords are passed only for the active job and are not stored in job
  history. The output searchable PDF is not encrypted.
- Every selected PDF page is rasterized before OCR. Source annotations,
  actions, forms, embedded objects and bookmarks are not copied into the
  output; the source PDF is never modified.
- EXIF orientation is applied to image inputs and images are normalized to
  metadata-light PNG with a white background before OCR.
- Tesseract is started by absolute executable path, without a shell, with a
  restricted environment and private working directory.
- Windows uses a kill-on-job-close Job Object; POSIX uses a dedicated process
  session. Cancellation and timeout target the complete OCR process tree.
- Output is created exclusively. Existing output files are never overwritten.
- The runtime resolver never attempts an online download.

## Validation required before release

- [x] Build the pinned static-CRT Tesseract runtime on a Windows runner.
- [x] Verify the executable version and loadability of `eng`, `mya` and `osd`.
- [x] Verify `configs/pdf`, `configs/txt` and the runtime integrity manifest.
- [x] Verify that the frozen application can produce image-based searchable
      PDFs and OCR an existing scanned PDF offline.
- [x] Verify that the installed application does not require a machine-wide
      Visual C++ Redistributable or Leptonica DLL.
- [x] Compare PSM 3, 4, 6 and 11 across all five synthetic cases; record CER, WER and runtime.
- [x] Verify all three pinned Pyidaungsu font faces load and render Myanmar
      Regular/Bold text, mixed Myanmar-English text and Myanmar numerals in
      the frozen Windows application smoke test. This is a glyph-render
      regression check, not a representative typography review.
- [x] Verify frozen synthetic two-page image-only PDF OCR preserves page count
      and exposes Myanmar Unicode text on each output page in the Windows
      package smoke test. Representative real-document reading order,
      alignment and text quality remain Gate 3/Gate 6 acceptance work.
- [ ] Compare `tessdata_fast` and `tessdata_best` model quality using a controlled corpus.
- [ ] Validate against a consented, representative office-document sample set.
- [ ] Review redistributable licenses and select the Qt/PySide6 license path.

A green Python unit-test run alone does not mean OCR recognition accuracy is
production-validated. The synthetic corpus is a regression fixture, not a
claim of real-world accuracy.

The project provides a private local evaluator at `scripts/evaluate_ocr_corpus.py`.
It accepts a versioned local manifest, invokes the bundled OCR engine through
`ConversionService`, reports per-case and pooled CER/WER/runtime metrics, and
stores no recognized text or ground truth in its JSON report. Real corpus data
must remain outside this public repository. See `docs/ocr-acceptance-protocol.md`
for consent, ground-truth, review and acceptance requirements.

## Myanmar OCR reference corpus

The Windows packaging workflow generates five deterministic synthetic
office-style samples with the unmodified Pyidaungsu 2.5.3 Regular, Bold and
Numbers fonts. They cover an office letter, Myanmar numerals and amounts,
mixed English/Myanmar text, a wagon application and a goods-statistics
summary. The examples use fictional data and do not reproduce actual railway
orders, customer data, licence numbers or official forms.

The original TTF source files are stored under `tests/assets/ocr/fonts`
for deterministic corpus generation. The Windows packaging build also copies
the same unmodified font binaries into the installed application runtime and
includes their OFL/copyright notices. The reference images are generated on
the Windows runner; each image has a UTF-8 ground-truth text file and a manifest. The frozen smoke test records character similarity, Character Error Rate
(CER), whitespace-tokenized Word Error Rate (WER), recognition time and
per-sample PSM 3/4/6/11 benchmark results in
`IUC-OCR-reference-report.json`. It reports the best PSM for each synthetic
sample using CER then WER; this is diagnostic evidence only and is not used to
silently change a user-selected OCR mode.

The reference corpus records PSM 11 as its provisional baseline because
the 2026-12-07 Windows x64 PSM comparison found the lowest CER on four of
the five synthetic cases and a tie with PSM 6 on the fifth. Mean synthetic
per-case CER was 4.98% with PSM 11 versus 32.30% with PSM 6. The frozen
report's top-level case metrics use the corpus's PSM 11 baseline, while the
separate benchmark table continues to measure PSM 3, 4, 6 and 11. The desktop
UI preselects PSM 11 but keeps all supported modes selectable. This result
applies only to this fixed synthetic corpus; it is not evidence that PSM 11
is best for every scan.
WER uses whitespace tokenization, which is a coarse measure for Myanmar
prose because word boundaries are not consistently represented by spaces.
CER is the stronger regression metric for Myanmar character sequences, but it
still does not measure visual layout, reading order or semantic correctness.
Neither metric substitutes for human validation. Do not claim a production
accuracy percentage until a separate, consented reference set has been
reviewed and thresholds agreed.
