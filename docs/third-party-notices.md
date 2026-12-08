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

## Qt / PySide6 license decision — release blocker

The pinned PySide6-Essentials and shiboken6 wheel metadata lists alternative
LGPL/GPL license expressions. The repository now includes the standard
LGPL-3.0-only, GPL-2.0-only and GPL-3.0-only license texts under
`licenses/Qt/`. They were copied unmodified from SPDX License List data at
commit `cc4fe1ac462bd3ad3c81a07234baf7d9541ee871`; the source Git blob IDs are
pinned and verified by `scripts/prepare_windows_package.py`.

**The project owner has not selected a Qt license mode.** The build audit
therefore records `qt_license_mode = unselected`,
`redistribution_cleared = false`, and `license_review_required = true`.
Including license texts does not grant a Qt commercial license or prove LGPL
compliance. Before a public release, the owner must choose an applicable path
and obtain independent review of the exact modules/binaries, dynamic linking
and replacement rights, corresponding-source offer, notices and installer
behavior.

Official references:

- https://doc.qt.io/qtforpython-6/licenses.html
- https://www.qt.io/development/open-source-lgpl-obligations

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
