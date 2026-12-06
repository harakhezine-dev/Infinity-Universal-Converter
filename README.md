# Infinity Universal Converter

- Desktop shortcut and executable: **IUC**
- Full application name: **Infinity Universal Converter**

The Windows executable and Desktop shortcut will use the short name `IUC`. The
main application interface displays the full name `Infinity Universal Converter`.
The per-user data directory remains `InfinityUniversalConverter` to keep user
settings stable across upgrades.

Free, offline-first universal file conversion application for Windows 10 and Windows 11.

## Project Goals

- Single self-contained Windows installer.
- Offline operation after installation.
- Myanmar Unicode and English support.
- PDF, image and Office document conversion.
- English and Myanmar OCR.
- Batch processing and conversion history.
- Secure file handling and reliable error recovery.
- No paid APIs, subscriptions or required commercial software.

## Development Environment

The project is developed and managed from Android using Termux.

Windows application builds and Windows-specific tests run through
GitHub Actions hosted Windows runners.

## Supported Python Version

Python 3.12.x for the Windows application build.

Termux Python is used for development automation and repository management,
not as the Windows application runtime.

## Project Status

The project is in active development. The current desktop application includes:

- A PySide6 image-conversion tab for PNG, JPEG, WEBP, BMP and TIFF.
- A separate PDF Tools tab integrated into the main window.
- PDF-to-image rendering and PDF splitting as verified ZIP packages.
- PDF page extraction, multi-file merge and lossless structural optimization.
- Multi-image to multi-page PDF conversion.
- Background batch jobs, per-file states, progress and cooperative cancellation.
- Offline conversion engines using Pillow, pypdf and PDFium.

The image and PDF workflows are covered by automated tests on Ubuntu and
Windows GitHub Actions runners. Automated tests do not replace manual
validation on supported Windows 10/11 installations or verification with
representative business documents.

The following release work remains incomplete:

- Office document conversion (DOCX, XLSX, PPTX, CSV, TXT and Markdown).
- English/Myanmar OCR and searchable-PDF workflows.
- Persistent conversion history and retention management.
- Windows EXE and installer packaging, startup checks and offline deployment tests.
- Exact binary dependency license notices for the packaged Windows runtime.
- Manual Windows 10/11 GUI validation, extended stress and memory testing.

**Security limitation:** replacing an existing output file is deliberately
unsupported on Windows at this stage. The application fails closed and asks
the user to choose a new output filename rather than risk overwriting a file
that may have changed concurrently.

## Author

Aung Myint Mo
