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

Phase 4 is in progress. A built-in raster engine supports PNG, JPEG, WEBP, BMP
and TIFF conversion. The PySide6 desktop workflow includes an image queue,
output settings, background jobs, per-file status and cooperative cancellation.
Raster image conversion is available from the desktop UI. PDF render/split, page extraction, merge, lossless structural optimization and image-to-PDF engines are now in development and covered by tests. PDF UI integration, Office, OCR, persistent job history and Windows packaging remain incomplete.

## Author

Aung Myint Mo
