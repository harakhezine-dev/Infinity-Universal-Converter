# Third-party notices — IUC desktop

This file records the direct runtime dependencies, native OCR components,
font test fixtures and release obligations. The exact wheel/native license
files are copied into the Windows validation package. This inventory is not
a legal opinion or a release authorization.

## Direct Python dependencies

| Package | Pinned version | License metadata |
|---|---:|---|
| pypdf | 7.2.0 | BSD-3-Clause |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| cffi | 2.1.1 | MIT-0 |
| pycparser | 3.12 | BSD-3-Clause |
| PySide6-Essentials | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| shiboken6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| pypdfium2 | 5.15.2 | Apache-2.0 / BSD-3-Clause |
| PDFium bundled by pypdfium2 | Wheel-specific | BSD-style license plus bundled dependency licenses |
| Pillow | 13.0.0 | MIT-CMU |

The packaging script inspects the exact installed Windows wheels and copies
their license/copyright files. It fails if required wheel notices or PDFium
bundled dependency licenses cannot be found.

## CPython native runtime components

The Windows build currently pins CPython 3.12.10 and cryptography 51.0.1. Its native runtime inventory includes CPython's OpenSSL 3.0.16 shared DLL pair. The official Windows cryptography 51.0.1 wheel statically links OpenSSL 4.1.1 into its native `_rust` extension and does not ship a separate libcrypto/libssl DLL pair. Packaging queries and verifies the cryptography backend version, records the exact native extension filename and SHA-256, and fails if unexpected shared OpenSSL DLLs appear in the wheel. The upstream Apache-2.0 license text is copied from licenses/OpenSSL/LICENSE.txt for both runtime integrations. It also records the exact SQLite runtime version with a public-domain notice.

The native inventory also identifies Microsoft Windows API-set forwarders and Microsoft Visual C++ / Universal CRT runtime DLLs. They remain subject to exact binary provenance, applicable Microsoft redistribution terms and target Windows 10/11 availability review. A path inside a PySide6 or Shiboken directory does not make a Microsoft runtime DLL a Qt component.

## Selected application and Qt / PySide6 licensing model

The original Infinity Universal Converter application code and materials are
proprietary under the repository root LICENSE. The project has selected the
LGPL-3.0-only option for PySide6-Essentials 6.12.1, Shiboken6 6.12.1 and only
those Qt 6.12.1 shared libraries whose exact module licenses permit LGPLv3
redistribution. A Qt commercial license has not been purchased.

The PySide6-Essentials and Shiboken6 wheel metadata lists alternative
LGPL/GPL license expressions. The project elects LGPL-3.0-only for eligible
components; this does not change the license of any GPL-only Qt module.
The exact Windows DLL, plugin and extension-module inventory must be checked
for each build, and any GPL-only component is a release blocker unless
separately resolved.

The complete LGPL-3.0-only license text and selected-license notice are
maintained under licenses/Qt/. The installer preparation copies the
proprietary application license, Qt LGPL text, corresponding-source offer
and exact wheel/native license notices into the package. The application
provides a Help > Open Source Licenses view so users can inspect the notices.

The Windows bundle is PyInstaller one-folder, with Qt shared libraries kept as
separate files. Source inspection found that the ordinary application startup
does not enforce the runtime SHA-256 package manifest, which is generated for
packaging and test validation. This is a useful design indicator, not proof
that all packaged modules can be replaced and relinked. A real Windows client
replacement test remains required.

The matching source offer and checksum-pinned Qt 6.12.1 / PySide-Shiboken
6.12.1 source-bundle builder are documented in
docs/qt-lgplv3-compliance.md. A temporary Actions artifact does not replace
publishing the matching corresponding-source bundle alongside a public
binary release.

Official references:

- https://doc.qt.io/qtforpython-6/licenses.html
- https://www.qt.io/development/open-source-lgpl-obligations
- https://download.qt.io/official_releases/qt/6.12/6.12.1/single/
- https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/

This inventory is not a legal opinion. LGPLv3 compliance, component-specific
redistribution permissions and the relevant jurisdiction must be reviewed by
a qualified legal reviewer before public binary distribution. The generated
audit intentionally keeps redistribution_cleared=false.

## Offline OCR runtime (Windows x64)

The Windows packaging workflow builds the OCR runtime from pinned source
rather than downloading an unverified third-party installer:

- Tesseract OCR 5.5.5 source, Apache-2.0.
- English `eng`: `tessdata_fast`, Apache-2.0.
- Myanmar `mya`: `tessdata_best`, Apache-2.0, selected for the Myanmar
  office-document accuracy target.
- Orientation data `osd`: `tessdata_fast`, Apache-2.0.
- Leptonica and native transitive libraries built through the pinned vcpkg
  checkout using the `x64-windows-static` triplet. The Tesseract executable
  uses `WIN32_MT_BUILD=ON` so its MSVC CRT is statically linked.

The runtime builder verifies the source commit and Git blob ID of every
traineddata file, then includes a SHA-256/size inventory for all runtime
executables, model data, configuration files and license notices. Exact
copyright/redistribution notices from installed vcpkg ports and both
traineddata repositories are copied into the package.

The runtime license inventory must still be reviewed for each release.
Presence of a license file or SPDX identifier is not, by itself, legal
clearance.

## Bundled Pyidaungsu runtime fonts

The Windows application bundles the unmodified Pyidaungsu 2.5.3 Regular,
Bold and Numbers TTFs as runtime assets. The packaging step verifies each
upstream Git blob ID and SHA-256 before copying the files to the frozen
application's `fonts/` directory. A versioned runtime-font manifest records
the family, style, size and digest of every face.

The Qt application registers these files in-process with
`QFontDatabase.addApplicationFont`. It does not install fonts to the Windows
Fonts directory, write to the system font registry or modify machine-wide
font settings. The original TTFs are also retained under
`tests/assets/ocr/fonts/` as source fixtures for deterministic synthetic
OCR corpus generation.

The full OFL-1.1 text and font-specific attribution notices are included in
the packaged `_licenses/Pyidaungsu/` directory. The official Myanmar Unicode
Migration and Myanmar Computer Federation pages list these font variants and
state that Pyidaungsu is licensed under the SIL Open Font License (OFL).

Official references:

- https://mmunicode.org.mm/fonts/
- https://mcf.org.mm/pyidaungsu-font

The font object identifiers are pinned in
`scripts/prepare_windows_package.py` and
`scripts/prepare_ocr_reference_corpus.py`. These records document the
selected font license and included notices; they are not a substitute for
release-specific legal review.
