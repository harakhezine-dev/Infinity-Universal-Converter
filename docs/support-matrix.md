# Supported format and operation matrix

This matrix describes the current implementation, not a promise that every
workflow is production-ready. A feature is release-supported only after the
matching engine tests, Windows packaged smoke tests and Windows 10/11 client
acceptance evidence are complete.

## Raster images

| Input | Output | Operation | Notes / limits |
|---|---|---|---|
| PNG, JPEG, WEBP, BMP, TIFF | PNG, JPEG, WEBP, BMP, TIFF | Convert / batch convert | Pillow-based; 40 million pixels per image; output metadata is normalized rather than promised byte-for-byte preserved |

Animated/multi-frame image conversion is not currently advertised as an animation-preserving workflow. Each accepted input is validated before processing.

## PDF

| Input | Output | Operation | Notes / limits |
|---|---|---|---|
| PDF | PNG, JPEG, WEBP, BMP, TIFF in ZIP | Render selected pages | PDFium; max 500 selected pages; 40 million pixels per page and 150 million total render pixels |
| PDF | ZIP of page PDFs | Split | Bounded page selection |
| PDF | PDF | Extract selected pages | Source remains unchanged |
| Multiple PDFs | PDF | Merge | Encrypted input requires a supplied password |
| PDF | PDF | Structural optimization | Lossless structural rewrite; does not promise visual size reduction |
| Images | PDF | Create multi-page PDF | Bounded image dimensions and total output |
| PDF | Searchable PDF | Multi-page OCR | Tesseract + PDFium; max 500 MiB input, 100 selected pages, 72–300 DPI, 40 million pixels/page, 150 million pixels total, 512 MiB output, 30-minute total time limit |

PDF OCR rasterizes every selected source page before OCR. This prevents source
annotations, actions, forms, embedded objects and bookmarks from being copied
into the output. The output is not encrypted, even when the input required a
password. The input file is never modified. Text-layer alignment, visual
fidelity and recognition quality still require real-document validation.

## OCR images

| Input | Output | Languages | Notes / limits |
|---|---|---|---|
| PNG, JPEG, WEBP, BMP, TIFF | UTF-8 TXT | eng, mya, eng+mya | 80 MiB input, 40 million pixels, 16 MiB text output |
| PNG, JPEG, WEBP, BMP, TIFF | Searchable PDF | eng, mya, eng+mya | 80 MiB input, 40 million pixels, 128 MiB output |

OCR uses bundled Tesseract 5.5.5. English uses `tessdata_fast`, Myanmar uses
`tessdata_best`, and OSD uses the fast orientation model. Available page
segmentation modes are 1, 3, 4, 5, 6, 7, 11, 12 and 13. Modes 1 and 12 require
the bundled OSD data. Each Tesseract process has a bounded timeout.

The synthetic Pyidaungsu regression corpus covers five office-style examples.
PSM 11 is the current starting selection because it produced the lowest CER
on four samples and tied PSM 6 on the fifth. All modes remain selectable.
The Windows package smoke test compares PSM 3, 4, 6 and 11 for every sample
and reports similarity, CER, whitespace-tokenized WER and runtime. These are
regression measurements only, not a claim of production accuracy or evidence
that one PSM is best for every real document.

## Office structural text extraction

| Input | Output | Operation | What is preserved |
|---|---|---|---|
| DOCX | TXT, Markdown | Extract text | Paragraph order, heading styles and table text |
| PPTX | TXT, Markdown | Extract text | Slide order and text runs |
| XLSX | CSV, TSV, Markdown | Extract worksheet data | Cell values and selected worksheet |
| XLSX | ZIP of CSV files | Export all worksheets | Worksheet data and export manifest |

Office package processing uses Python's standard library and bounded OOXML
inspection. It rejects macros, ActiveX, embedded objects, external links,
unsafe ZIP entries and dangerous XML constructs. It does not preserve page
layout, images, charts, animations, formulas as calculated values, fonts or
presentation fidelity. Office-to-PDF and layout-preserving conversion are
not yet supported.

## Text and tabular data

| Input | Output | Operation |
|---|---|---|
| TXT | Markdown | Plain text to Markdown |
| TXT | CSV | One-column CSV export |
| Markdown | TXT | Remove Markdown formatting |
| CSV | TXT | Tab-separated text |
| CSV | Markdown | Markdown table |

Text and CSV processing uses UTF-8 with explicit size, row, column, field and
output limits. CSV formula-like text fields are protected against spreadsheet
formula injection; numeric negative values remain numeric.

## Cross-cutting behavior

- Conversion processing is local/offline; no first-run engine download.
- Batch jobs expose per-file state, progress and cooperative cancellation.
- Passwords are ephemeral job inputs and are excluded from job history.
- Existing output files are never silently overwritten.
- On Windows, secure replacement of an existing output is not implemented;
  choose a new output filename.
- Job history stores metadata, not document contents or OCR text.
- System/Light/Dark themes, a persistent Reduce motion preference and eased progress animations are available.
- Pyidaungsu 2.5.3 Regular, Bold and Numbers are prepared as application-bundled font faces for process-local Qt rendering; Windows packaged and client rendering still require validation.

## Planned / not yet release-supported

- Layout-preserving DOCX/XLSX/PPTX conversion and Office-to-PDF through a
  separately selected, bundled rendering engine.
- OCR accuracy validation against consented, representative office scans,
  with reviewed CER/WER thresholds and known-failure documentation.
- Age-based history retention, history search/filter and output-opening actions.
- Expanded Windows 10/11 client compatibility, offline acceptance and
  accessibility validation.
- Qt/PySide6 license-path selection, application root LICENSE, code signing
  and final redistribution clearance.
