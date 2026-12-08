# Supported format and operation matrix
**Matrix ID:** IUC-SCOPE-3.0.0 / revision 1.0.2
**Application version:** 3.0.0
**Last reviewed:** 2026-12-08
**Status:** implementation scope; not a production-release approval
This is the versioned source of truth for the file formats, operations, operational
limits and behavior included in IUC 3.0.0. It describes what the current code
implements. An operation is not **release-supported** until its automated tests,
frozen Windows package tests, security review and applicable Windows client
acceptance have passed.
## Status definitions
- **Implemented:** code and automated tests exist. This status alone does not
  establish production readiness.
- **Implemented — acceptance pending:** code exists, but an important validation
  gate remains open (for example, OCR against representative real documents).
- **Not supported:** no conversion operation is exposed for that format or
  workflow in this application version.
- **Planned / excluded from 3.0.0:** intentionally not included in the 3.0.0
  operation contract. Do not advertise it as available.
## Supported conversion operations
### Raster images
| Input | Output | Operation | Implementation behavior and limits | Status |
|---|---|---|---|---|
| PNG, JPEG/JPG, WEBP, BMP, TIFF/TIF | PNG, JPEG/JPG, WEBP, BMP, TIFF/TIF | Convert and batch convert | Pillow; maximum 40,000,000 pixels per image; JPEG quality 1–100 (default 90); WEBP quality 1–100 or lossless; JPEG/BMP background is #RRGGBB; explicit frame index required for multi-frame inputs | Implemented |
| Multi-frame GIF | — | — | GIF is detection-only; no GIF conversion or animation-preserving export | Not supported |
| Multi-frame TIFF | One selected frame/page to one raster output | Frame selection | An explicit zero-based frame index is required when the source has multiple frames/pages; this is not an animation-preserving workflow | Implemented |
The raster engine verifies the decoded image format against the input extension.
EXIF orientation is applied to pixels. EXIF/XMP and unrelated metadata are not
promised to survive. Transparent pixels are composited on white by default for
JPEG/BMP, or on the configured background.

For raster conversion, a multi-frame input or multi-page TIFF must be reduced
to one explicitly selected frame using the zero-based frame index. The
application does not claim to preserve GIF/TIFF animation or all pages in a
single raster output.
### PDF and image/PDF operations
| Input | Output | Operation | Implementation behavior and limits | Status |
|---|---|---|---|---|
| PDF | ZIP containing PNG, JPEG or WEBP files plus a manifest | Render selected pages | PDFium; 72–300 DPI (default 150); maximum 500 selected pages; 40,000,000 pixels/page; 150,000,000 total render pixels; maximum 20,000 pixels on either rendered dimension; 1 GiB image-payload ceiling | Implemented |
| PDF | ZIP containing one PDF per selected page plus a manifest | Split selected pages | Maximum 500 selected pages; ZIP output ceiling 1 GiB | Implemented |
| PDF | PDF | Extract selected pages | Maximum parsed source length 2,000 pages; selected range must be valid | Implemented |
| Two or more PDFs | PDF | Merge | Maximum 51 input files and 2,000 merged pages; encrypted inputs require the active job password | Implemented |
| PDF | PDF | Optimize (lossless structural rewrite) | Rewrites document structure/content streams; does not downsample or recompress embedded images and may produce a larger file | Implemented |
| PNG, JPEG/JPG, WEBP, BMP, TIFF/TIF | Multi-page PDF | Create PDF from images | Maximum 51 input images; 40,000,000 pixels per image; 100,000,000 combined pixels; configurable 72–300 DPI (default 150); JPEG quality 1–100 | Implemented |
| PDF | Searchable PDF | Multi-page OCR | See the dedicated PDF OCR limits under OCR below; source pages are rasterized and rebuilt | Implemented — acceptance pending |
PDF render output is **PNG, JPEG or WEBP only**. BMP and TIFF are accepted as
image-to-PDF inputs, not as PDF-render output formats. Image-to-PDF rejects
multi-frame files, including multi-page TIFF; use one single-frame image per
input file. Render and split results
are ZIP packages, not loose collections of files. PDF rewriting may remove
interactive forms, annotations, actions, embedded objects, portfolios or
bookmarks and may invalidate digital signatures. The original source is never
modified.
### OCR
| Input | Output | Languages | Implementation behavior and limits | Status |
|---|---|---|---|---|
| PNG, JPEG/JPG, WEBP, BMP, TIFF/TIF | UTF-8 TXT | English (eng), Myanmar (mya), both (eng+mya) | 80 MiB input; 40,000,000 pixels; 16 MiB text output; default process timeout 180 seconds, allowed 5–300 seconds | Implemented — acceptance pending |
| PNG, JPEG/JPG, WEBP, BMP, TIFF/TIF | Searchable PDF | English, Myanmar, both | 80 MiB input; 40,000,000 pixels; 128 MiB output; default process timeout 180 seconds, allowed 5–300 seconds | Implemented — acceptance pending |
| PDF | Searchable PDF | English, Myanmar, both | 500 MiB input; up to 100 selected pages; 72–300 DPI (default 150); 40,000,000 pixels/page; 150,000,000 total pixels; 512 MiB output; 30-minute total time limit; per-page Tesseract timeout 5–300 seconds (default 120) | Implemented — acceptance pending |
The packaged OCR engine target is Tesseract 5.5.5 x64 with bundled eng, mya
and osd data. The currently approved segmentation modes are 1, 3, 4, 5, 6, 7,
11, 12 and 13; modes 1 and 12 require OSD data. The default PSM is 11.
The installed application does not download the executable or traineddata.
OCR image input must contain exactly one frame/page. Animated or multi-page
images, including multi-page TIFF files, are rejected; split them into
single-page images first. Image-to-PDF input likewise requires one frame/page
per selected image file.

OCR accuracy is not yet accepted for production documents. The current
five-example Pyidaungsu corpus is synthetic and is a regression fixture only.
It does not establish real-world Myanmar OCR accuracy, reliable recognition
of every railway form, or correct text-layer alignment on scanned PDFs.
### Office Open XML structural extraction
| Input | Output | Operation | What is and is not preserved | Status |
|---|---|---|---|---|
| DOCX | TXT, Markdown | Extract text | Paragraph order, heading style information and table text; not page layout, images, embedded objects, comments, fields or pagination | Implemented |
| PPTX | TXT, Markdown | Extract text | Presentation/slide order and text runs; not slide layout, images, charts, animations, transitions or speaker-note fidelity | Implemented |
| XLSX | CSV, tab-separated TXT, Markdown | Extract worksheet data | Stored cell values and selected worksheet; formulas are not recalculated and date serials are not formatted | Implemented |
| XLSX | ZIP of CSV files and manifest | Export all worksheets | One CSV per worksheet; output is values-as-stored, not a recalculated workbook | Implemented |
Office extraction is bounded OOXML structural text/data extraction using
Python's standard library. The engine rejects unsafe ZIP paths, corrupt
packages, macros/VBA, ActiveX, OLE embeddings, external links, unsupported
compression methods and dangerous XML declarations. It does not provide
Microsoft Office rendering or full-fidelity document conversion.

Office safety/resource ceilings: 128 MiB input; at most 10,000 ZIP entries;
64 MiB per package member; 512 MiB combined uncompressed package size;
maximum compression ratio 250:1; 16 MiB per XML part; 64 MiB output;
250,000 worksheet rows, 4,096 columns and 250,000 cells per worksheet;
500,000 expanded cells per workbook. These are engine guards, not guarantees
that every file near a limit will fit in available memory.
### Text and tabular data
| Input | Output | Operation | Notes | Status |
|---|---|---|---|---|
| TXT | Markdown | Convert plain text to Markdown | Basic text-to-Markdown formatting | Implemented |
| TXT | CSV | Export one CSV field per source line | One-column CSV; it does not infer a table | Implemented |
| Markdown | TXT | Remove Markdown formatting | Text-oriented conversion; not a full CommonMark renderer | Implemented |
| CSV | TXT | Export tab-separated text | UTF-8 | Implemented |
| CSV | Markdown | Render a Markdown table | First record is used as the table header | Implemented |
These are the supported text-engine pairs. Other pairings, round-trip fidelity
and automatic encoding conversion are not promised. CSV-like formula-leading
text is protected against spreadsheet formula injection; numeric negative
values remain numeric.

Text/CSV safety ceilings: 32 MiB input; 200,000 CSV rows; 4,096 columns
per CSV row; 1 MiB per CSV field; 64 MiB converted output. CSV input must be
valid UTF-8 and structurally valid for Python's strict CSV reader.
## Detection-only formats
The offline FileDetector recognizes extension/signature hints for PDF, PNG,
JPEG, GIF, TIFF, BMP, WEBP, WAV, MP3, ZIP containers, legacy OLE Office files
(DOC/XLS/PPT), OOXML containers (DOCX/XLSX/PPTX) and OpenDocument ZIP
containers (ODT/ODS/ODP).
Detection is not conversion support, malware scanning or proof that the complete
file/container is valid. The detector reads a bounded 64-byte prefix and
compares available signature, extension and MIME hints. A ZIP signature does
not prove that a DOCX/XLSX/PPTX package is structurally valid. Full container
validation occurs only in the relevant conversion engine.
**Detection-only / no converter in 3.0.0:** GIF, WAV, MP3, generic ZIP,
legacy DOC/XLS/PPT and ODT/ODS/ODP. These must not be presented as convertible.
## Cross-cutting operational limits
| Boundary | Defined limit / behavior |
|---|---|
| One input file | Maximum 500 MiB by default (PathValidator); a smaller validator limit may be configured by the caller |
| One conversion job | Maximum 1 GiB combined input bytes across its primary and additional input files |
| UI batch | Maximum 51 input files in each conversion workspace |
| Conversion concurrency | A single shared worker slot is used by the desktop workspaces; a batch is processed sequentially |
| Temporary input | Inputs are validated and copied to private per-job snapshots before the engine processes them |
| Output staging | Engine output is written to a private staging location and validated before publication |
| Output publication | Existing destinations are not overwritten by default; UI plans collision-free names; publication revalidates the destination and uses no-replace semantics |
| Windows overwrite | Explicit replacement of an existing output is deliberately rejected; users must select a new output filename |
| Cancellation | Built-in Pillow, PDF/PDFium, OCR, OOXML and text engines execute in disposable child processes. Parent cancellation terminates the worker process tree and escalates to hard kill; OCR also contains its Tesseract child. Plugin engines retain their separate execution contract and are not covered by this built-in worker guarantee |
| Partial results | A failed or cancelled conversion must not publish its staged partial output; already completed independent files in a batch remain completed |
| Crash recovery | Running history records are marked failed on the next application start; jobs are not automatically resumed or replayed |
| History | Local SQLite metadata only; record-count retention defaults to 2,000 and is configurable from 100 to 10,000. Optional age retention is disabled by default (0) and can be set from 1 to 3,650 days; it prunes terminal records only. Local text search and status filtering do not modify stored records. Output/file-location opening is user-triggered and rejects symlink/reparse-point components in the selected output path. CSV export remains metadata-only; document contents, OCR text and conversion options are not exported. |
| Settings | Local UTF-8 JSON; settings file maximum 1 MiB |
| Network | Conversion engines run locally; no runtime cloud conversion, telemetry or first-run engine/model download |
| Native worker resources | Each built-in engine worker is capped at 3 GiB address space/process memory, 1,800 seconds CPU time and 1,800 seconds wall time; POSIX additionally caps one output file at 1 GiB and open descriptors at 128. Windows applies memory/CPU limits through a Job Object and fails closed if assignment fails |\n| Global resource reservation | There is no hard aggregate process-RAM ceiling for the whole application (parent plus worker), global output-disk quota or disk-space reservation. The per-worker ceiling does not guarantee that every input near a format limit fits in available system memory |
History records contain job identifiers, input/output paths, statuses,
timestamps, progress and bounded error text. Document contents, OCR text,
conversion options and PDF passwords are excluded. CSV history export includes
local paths and error messages, so the user must treat the exported report as
sensitive local metadata.
The normal UI generates a non-existing output name (using an operation suffix
or numeric suffix where needed). The conversion service independently refuses
a destination that appears or changes before publication. A cleanup failure
for temporary staging is surfaced as an error; automatic resume/recovery of
partial conversions is not promised.
## Application shell and workflow scope
- Windows desktop UI built with PySide6; Myanmar (my) is the default UI
  language and English (en) is selectable.
- System, Light and Dark appearance modes and a persistent Reduce motion
  preference are available.
- Five workspaces are present: Image Converter, PDF Tools, Office Tools,
  OCR Tools and History.
- The keyboard-first command palette is opened with Ctrl+K. Workspace
  navigation uses Ctrl+1 through Ctrl+5; other shortcut behavior is documented
  in docs/ui-ux.md.
- Batch queues report per-file state and progress. Progress counts completed
  files rather than guessing internal percentage for libraries that do not
  expose it.
- History supports refresh, clear terminal records, delete one terminal
  record, record-count and opt-in age retention, local text/status filtering,
  safe user-triggered output/folder opening and metadata-only CSV export.
## Reproducible reference corpus and acceptance boundary
The versioned OCR fixture is tests/assets/ocr/corpus.json (schema version 1).
It defines five deterministic, synthetic office-style examples: an office
letter, Myanmar numbers/amounts, mixed English/Myanmar text, a wagon
application and a goods-statistics summary. It uses the pinned Pyidaungsu
2.5.3 Regular, Bold and Numbers font assets under tests/assets/ocr/fonts;
the packaging workflow renders its reference images and records ground truth,
CER, whitespace-tokenized WER, recognition time and selected PSM benchmark
results.
The corpus is reproducible regression evidence, not a representative
production corpus. Real-document OCR thresholds, alignment review and
consented representative samples remain Gate 3 work. Windows 10/11 clean
client acceptance, security acceptance, licensing, signing and release
approval remain later gates.
## Explicitly excluded from application version 3.0.0
- Layout-preserving DOCX/XLSX/PPTX conversion and Office-to-PDF rendering.
- GIF animation conversion and GIF export.
- HEIC/HEIF, camera RAW formats, audio/video conversion and archive extraction.
- ODT/ODS/ODP conversion.
- PDF-render output as BMP or TIFF.

- Cross-device/cloud synchronization or any online conversion service.
Do not advertise an excluded operation as available. Changes to this contract
require a matrix revision, matching implementation/tests and a release-scope
review.
