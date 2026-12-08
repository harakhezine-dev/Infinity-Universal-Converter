# Phase 2 — Core Architecture

## Design boundaries

- `app/core`: application paths, validated settings, logging, and shared errors.
- `app/engines`: conversion request/result contracts and explicit engine registration.
- `app/services`: conversion orchestration; UI code must not perform conversions directly.
- `app/ui`: PySide6 desktop shell and application lifecycle.
- `tests/unit`: deterministic tests for settings, engine selection, orchestration, and GUI startup.

## Runtime principles

1. The application is offline-first. No cloud inference, remote conversion API, telemetry, or network request is part of the core.
2. Myanmar (`my`) is the default interface language. English (`en`) is available as a preference.
3. Preferences are stored as UTF-8 JSON beneath the per-user application data directory. Saves use a temporary file and atomic replace.
4. Logs rotate and are stored locally. Do not log file contents, OCR text, credentials, or other document data.
5. Conversion engines are isolated behind `BaseConversionEngine`. A service chooses exactly one compatible engine and validates its output.
6. Existing outputs are not overwritten unless the request explicitly sets `overwrite=True`.
7. No concrete PDF, image, Office, or OCR engine is claimed to exist in this phase. Those are added and tested in later phases.

## Current desktop application

The PySide6 desktop application exposes five focused workspaces in one window:

- **Image Converter:** PNG, JPEG, WEBP, BMP and TIFF batch conversion.
- **PDF Tools:** PDF rendering, splitting, page extraction, merging, optimization and image-to-PDF workflows.
- **Office Tools:** bounded, offline structural text extraction from DOCX, PPTX and XLSX packages.
- **OCR Tools:** bundled Tesseract 5.5.5 image-to-text and image-to-searchable-PDF workflows for English and Myanmar.
- **History:** local SQLite job metadata, terminal-record cleanup, retention limits and CSV metadata export.

The shell uses a shared `JobManager`, `ConversionService` and single-slot `QThreadPool` for background work. UI code creates immutable jobs and presents worker signals; it does not invoke conversion engines directly. Inputs are snapshotted and outputs are validated/published by the service.

The visual system supports System, Light and Dark themes, Myanmar-first labels, accessible names and selection states, and short eased progress animations. The interface remains widget-based PySide6; animations are deliberately limited to progress feedback so they do not interfere with conversion throughput or cancellation.

Only workflows listed in the support matrix and backed by engine tests are advertised. Structural Office extraction is not described as layout-preserving conversion, and the synthetic Pyidaungsu OCR corpus is a regression fixture rather than evidence of production accuracy.

## Dependencies and licensing

The desktop extra pins PySide6-Essentials 6.12.1 for reproducible CI. The Essentials wheel contains the QtCore, QtGui, QtWidgets and QtSvg modules currently imported by IUC; the application does not currently require the optional PySide6 Addons, Qt PDF or Qt WebEngine wheels. PySide6-Essentials is available under LGPL/GPL and commercial licensing choices. Before redistribution, the project must include the required notices and license texts, preserve applicable LGPL rights (including replacement/relinking requirements where applicable), and audit every Qt module and bundled binary. “Free to download” does not remove redistribution obligations.


## Phase 3 — raster image conversion

The first concrete built-in engine is `ImageConversionEngine` (`pillow-raster`).
It is registered by `create_default_engine_registry()` and is invoked through
`ConversionService`, not directly by UI code.

- Supported inputs and outputs: PNG, JPEG/JPG, WEBP, BMP, TIFF/TIF.
- Pillow decoding verifies the actual image format against the input extension.
- A 40,000,000-pixel ceiling is enforced before full pixel decoding.
- Multi-frame inputs/pages require an explicit `frame_index`; the engine never
  silently discards additional frames.
- JPEG and BMP outputs flatten transparency against a configurable background.
- EXIF/XMP and unrelated metadata are intentionally not copied to output.
- The engine is offline and does not fetch resources or use a network API.
- Pillow is pinned in the desktop extra and must be included in redistribution
  notices and the final dependency/license inventory.


## Desktop image workflow

- `MainWindow` collects local raster inputs, format/options and output folder.
- `JobManager` owns immutable job snapshots and thread-safe cancellation tokens.
- `ImageConversionBatchWorker` executes queued jobs sequentially in
  `QThreadPool.globalInstance()`; it emits Qt signals that update the GUI thread.
- `ConversionService` snapshots inputs and validates output paths. Built-in
  Pillow, PDF/PDFium, OCR, OOXML and text engines execute through the fixed
  allow-listed spawn worker described in
  [native-worker-isolation.md](native-worker-isolation.md); the parent retains
  staging, result verification and publication. Trusted registered plugin
  engines retain their separate plugin execution contract.
- `ConversionRequest.cancellation_check` provides cooperative cancellation
  checkpoints without coupling engine contracts to the Qt worker classes.
- Batch progress counts completed files. It does not invent a percentage for
  internal image decode/encode work where the engine cannot report true progress.

## Built-in native worker security boundary

The parent `ConversionService` owns source validation/snapshots, private output
staging, output verification and atomic publication. A fixed allow-list routes
the built-in Pillow, PDF/PDFium, Tesseract OCR, OOXML and text engines to
disposable multiprocessing `spawn` workers. Plugins are not selected by this
worker entry point and retain the separately documented trusted-plugin
contract.

Worker options are bounded JSON-compatible data sent over IPC; passwords are
not placed in process command lines or persistent job history. POSIX workers
use a new process session and resource limits. Windows workers must be assigned
to a Job Object enforcing per-process memory and CPU-time limits plus
kill-on-close before a startup Event authorizes engine import/execution.
Assignment/configuration failure is fail-closed. Parent-side wall-clock timeout
and cancellation terminate the worker tree. These are per-worker limits, not
a global memory quota for the complete application.

The implementation and remaining platform-specific acceptance evidence are
tracked in [native-worker-isolation.md](native-worker-isolation.md) and
[gate-3-acceptance-matrix.md](gate-3-acceptance-matrix.md).


## Phase 5 — PDF engine

The PDF engine uses pypdf for document structure operations, cryptography for
AES-encrypted PDF handling and pypdfium2/PDFium for page rendering. PDF/image operations are invoked only through
`ConversionService`. Multi-input requests are validated and snapshotted
individually before engine execution; the service enforces a 1 GiB combined
input ceiling and rejects duplicate file identities or output/input aliases.

PDF render and split operations produce a ZIP archive because the conversion
service publishes one verified output file per job. Each archive contains a
manifest and numbered files. The UI must label these outputs as ZIP packages,
not as a single image/PDF.

Existing-output overwrite remains disabled on Windows. PDF rewriting may
invalidate digital signatures or remove unsupported interactive structures;
the original source is never modified.

## Windows output publication security boundary

Windows publication opens and validates the staged file and destination
directory as native handles, compares their volume/file identities, rejects
reparse points, and publishes with no-replace semantics. The final relative
rename uses `ntdll!NtSetInformationFile` with
`FileRenameInformation` (information class 10). The ordinary Win32
`SetFileInformationByHandle` wrapper returned `ERROR_INVALID_PARAMETER`
for a non-NULL `RootDirectory` on the hosted Windows runner; using the native
entry point avoids resolving the destination directory again by path.

This native NT entry point is a compatibility-sensitive boundary, not a
portable Win32 API guarantee. Windows CI covers the current layout and race
regressions on its hosted runner, but supported Windows 10/11 client builds,
filesystem variants and independent security review remain release gates.
There is deliberately no unsafe path-based fallback. If native publication
fails, the conversion fails closed and does not overwrite an existing target.


## Phase 5 — PDF Tools UI

- The MainWindow exposes separate Image Converter and PDF Tools tabs.
- `PdfToolsPanel` uses the shared `JobManager`, `ConversionService` and
  `QThreadPool` worker; it never calls PDF engines directly from the UI thread.
- PDF merge and Images-to-PDF are multi-input jobs. Every source is independently
  validated and copied into private snapshots by ConversionService.
- PDF passwords are supplied only in worker-owned ephemeral options; they are
  not stored in ConversionJob or SettingsStore and are cleared after use.
- The desktop dependency set includes pypdf 7.2.0, cryptography 51.0.1,
  cffi 2.1.1 and pycparser 3.12 so AES-encrypted PDF operations are supported;
  the packaged runtime tests both
  password validation and AES-256-R5 rendering.
- PDF render and split operations publish ZIP packages containing numbered
  outputs and a manifest.
- Lossless optimization reports actual input/output byte sizes; it does not
  promise a smaller file.


The MainWindow owns a dedicated single-slot `QThreadPool` shared by Image and
PDF Tools. This keeps conversion execution off the GUI thread while preventing
large raster/PDF jobs from running concurrently and increasing memory pressure.
