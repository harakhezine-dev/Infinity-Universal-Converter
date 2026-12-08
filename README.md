# Infinity Universal Converter

- Desktop shortcut and executable: **IUC**
- Full application name: **Infinity Universal Converter**

The Windows executable and Desktop shortcut use the short name `IUC`. The
main application interface displays the full name `Infinity Universal Converter`.
The per-user data directory remains `InfinityUniversalConverter` to keep user
settings stable across upgrades.

Offline-first universal file conversion application targeting Windows 10
(version 1809 or later) and Windows 11 x64. The exact supported input/output
pairs, operations, exclusions and resource ceilings are maintained in the
[versioned 3.0.0 support matrix](docs/support-matrix.md).
Qt 6.12 is the last Qt release line
that supports Windows 10. This is technical application compatibility, not a
claim that Windows 10 itself remains in standard Microsoft support. Windows 10
standard support ended on 2025-10-14. Microsoft's Consumer ESU period ended
on 2026-10-13. The later ESU dates (Year 2 through 2027-10-12 and Year 3
through 2028-10-10) apply to qualifying Windows 10 Enterprise, Education and
Pro editions in commercial use with the appropriate ESU coverage; they do
not extend ordinary consumer Windows 10 coverage. For normal use, Windows 11
is the recommended target. Windows 10 deployments should only be used where
the specific edition and device remain covered by an applicable lifecycle or
commercial ESU path.

## Project Goals

- Offline file conversion without paid APIs, hosted conversion services or runtime subscriptions.
- Myanmar Unicode and English support.
- PDF, image and Office document conversion.
- English and Myanmar OCR.
- Batch processing and conversion history.
- Secure file handling and reliable error recovery.

PySide6-Essentials on PyPI is published with open-source licensing options
(LGPLv3/GPLv2/GPLv3) as well as a commercial option. IUC uses the Essentials
wheel only; it does not currently require the separate Qt Addons, Pdf or
WebEngine packages. The packaged Essentials wheel also
contains a `LicenseRef-Qt-Commercial.txt` notice, which is retained in the
runtime audit. The project must select and comply with an appropriate Qt
licensing path before public binary distribution; copying a notice file alone
does not demonstrate compliance. See the
[PySide6-Essentials licensing statement](https://pypi.org/project/PySide6-Essentials/6.12.1/)
and [Qt licensing terms](https://doc.qt.io/qt-6/licensing.html).

## Development Environment

The project is developed and managed from Android using Termux.

Windows application builds and Windows-specific tests run through
GitHub Actions hosted Windows runners. Windows executables are built on a
Windows runner, not cross-compiled from Termux.

## Supported Python Version

Python 3.12.x for the Windows application build.

Termux Python is used for development automation and repository management,
not as the Windows application runtime.

## Project Status

The current desktop application includes:

- A PySide6 image-conversion tab for PNG, JPEG, WEBP, BMP and TIFF.
- A separate PDF Tools tab integrated into the main window.
- PDF-to-image rendering and PDF splitting as ZIP packages.
- PDF page extraction, multi-file merge, encrypted PDF input and lossless structural optimization.
- Multi-image to multi-page PDF conversion.
- A dedicated Office Tools tab with offline, text-only structural extraction:
  DOCX-to-TXT/Markdown, PPTX-to-TXT/Markdown and XLSX-to-CSV/TSV/Markdown
  or all worksheets to CSV files in ZIP.
- XLSX workbooks with multiple sheets require selecting a worksheet or
  exporting every worksheet to ZIP; formulas are not recalculated and date
  serials are not formatted.
- Office extraction uses the Python standard library and does not require
  Microsoft Office or LibreOffice. It does not preserve page/slide layout,
  images, charts, animations, embedded objects or Office-to-PDF fidelity.
- Bounded UTF-8 text conversion operations: TXT-to-Markdown, TXT-to-CSV,
  Markdown-to-TXT, CSV-to-TXT (tab-separated) and CSV-to-Markdown.
- Background batch jobs, per-file states, progress and cooperative cancellation.
- Adaptive System/Light/Dark desktop themes, consistent rounded controls, accessible focus/selection states and eased progress animations across conversion panels.
- Persistent SQLite job metadata history, with browsing, clearing terminal
  records, configurable record-count retention, individual terminal-record
  deletion and metadata-only CSV export.
- History intentionally excludes conversion options, passwords, document
  contents and OCR text. CSV exports contain local paths and status/error
  metadata, so users should store exported reports appropriately.
- Offline conversion engines using Python standard library, Pillow, pypdf, PDFium and a bundled Tesseract 5.5.5 OCR runtime with English/Myanmar language models.
- Image-to-TXT and image-to-searchable-PDF OCR, with English, Myanmar and combined-language selection. A synthetic reference corpus generated with Pyidaungsu Regular, Bold and Numbers is used by CI to check Myanmar Unicode extraction; the corpus is not a substitute for accuracy validation on representative real office scans.

An automated Windows x64 packaging pipeline is now implemented in
`.github/workflows/windows-package.yml`. A successful Windows Server 2025
GitHub Actions run has built the PyInstaller application, compiled the NSIS
per-user installer, installed and uninstalled the application, launched the
frozen executable, and exercised image conversion, PDF rendering, DOCX/XLSX
extraction, English OCR, searchable-PDF OCR and two-page Myanmar PDF OCR. The
same run measured the five synthetic Pyidaungsu reference cases and checked
all three bundled fonts; these are runtime smoke/regression checks, not
representative real-document accuracy acceptance.
The test also confirmed that uninstall preserves the per-user application
data directory. The pipeline creates installer, portable ZIP, source ZIP and
SHA-256 checksums as an internal Actions artifact; it does not publish a
GitHub Release or version tag. This is automated validation on a hosted
Windows Server runner, not manual acceptance on Windows 10/11 client devices.

The CI pipeline audits pinned Python dependency snapshots and generates two
CycloneDX reports: a full build-environment SBOM and a separate eight-package
runtime SBOM for the frozen application. This does not replace native DLL/OS
security review. The automated Windows packaging run is not a substitute for manual
installation and GUI validation on actual Windows 10 and Windows 11 systems.

The following release work remains incomplete:

- Layout-preserving Office conversion and Office-to-PDF workflows,
  including DOCX/XLSX/PPTX visual fidelity, charts, images, animations,
  embedded objects and Office round-trip writing. Current Office support is
  limited to structural text extraction into the output formats listed above.
- Multi-page PDF-to-searchable-PDF OCR is implemented and exercised by the Windows package smoke test. Human-reviewed Myanmar OCR accuracy and searchable text-layer alignment on representative, consented railway/business scans remain incomplete. Current OCR uses the bundled pinned Tesseract runtime and a synthetic Pyidaungsu reference corpus; CI measures observed similarity but does not establish production accuracy.
- The built-in text engine currently supports only the five operations listed
  above; it does not claim arbitrary TXT/CSV/Markdown round-trip conversion.
- Age-based history retention, history filtering and broader history recovery/
  export validation remain future enhancements; the current retention policy
  is a configurable maximum number of terminal records.
- Manual Windows 10 (1809+ with applicable ESU) / Windows 11 GUI validation,
  representative business documents, extended stress and memory testing.
- Release-specific review of all bundled Qt, PDFium, cryptography, cffi,
  pycparser and other dependency redistribution notices. The generated runtime inventory is not a legal
  opinion; the current Qt wheel notices require explicit review.
- Selection and addition of an application source-code license. No root
  `LICENSE` file has been selected yet.
- Code signing and an approved public release process.

**Windows output security:** handle-relative, no-replace publication uses
pinned native file/directory handles and `ntdll!NtSetInformationFile` with
`FileRenameInformation` (information class 10). Existing-file overwrite on
Windows remains deliberately fail-closed. Hosted Windows CI covers the current
native publication regressions; supported Windows 10/11 client-matrix testing
and independent security review are still required before this gate can close.

The staged release gates and the one-install/offline engine bundling contract are
tracked in [docs/release-readiness.md](docs/release-readiness.md).

## Author

Aung Myint Mo
