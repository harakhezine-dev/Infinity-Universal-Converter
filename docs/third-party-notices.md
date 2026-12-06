# Third-party notices — IUC desktop

This file records the direct PDF-engine dependencies, the cryptography provider
and its transitive runtime dependencies, and release obligations.
It is not a substitute for packaging the license files shipped by the actual
wheel distributions used for a release.

## Direct dependencies

| Package | Pinned version | License |
|---|---:|---|
| pypdf | 7.2.0 | BSD-3-Clause |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| cffi | 2.1.1 | MIT-0 |
| pycparser | 3.12 | BSD-3-Clause |
| PySide6-Essentials | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| shiboken6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| pypdfium2 | 5.15.2 | Apache-2.0 / BSD-3-Clause |
| PDFium bundled by pypdfium2 | Wheel-specific | BSD-style license plus third-party dependency licenses |
| Pillow | 13.0.0 | MIT-CMU |

## Binary redistribution requirement

The pypdfium2 project explicitly states that PDFium's license and the licenses
of PDFium's bundled dependencies must accompany binary distributions. The exact
license inventory can vary with the wheel/build configuration.

Before producing IUC EXE/installer/source release artifacts:

1. Inspect the exact wheels installed in the Windows build environment.
2. Copy the license texts and binary-build notices shipped by pypdfium2 into the
   application third-party notices directory.
3. Include pypdf's BSD-3-Clause license, cryptography's Apache-2.0/BSD-3-Clause
   license texts, cffi's MIT-0, pycparser's BSD-3-Clause, and Pillow's MIT-CMU license.
4. Include the Qt/PySide6-Essentials and shiboken6 license texts and notices
   for the exact Qt modules and binaries bundled.
5. Generate a complete, version-specific dependency inventory and verify that
   all required notices are present in the installer and source ZIP.

Do not claim the final installer is license-complete until this audit is done.

## Upstream references

- https://pypi.org/project/pypdf/
- https://pypi.org/project/pypdfium2/
- https://pypi.org/project/pillow/
- https://pypdfium2-team.github.io/pypdfium2/readme.html


## Offline OCR runtime (Windows x64)

The Windows packaging workflow builds the OCR runtime from pinned source rather
than downloading or bundling an unverified third-party installer:

- Tesseract OCR 5.5.5 source, Apache-2.0.
- `tessdata_fast` English (`eng`) and Myanmar (`mya`) LSTM trained data,
  Apache-2.0.
- Leptonica and native transitive libraries built through the pinned vcpkg
  checkout using the `x64-windows-static` triplet. The Tesseract executable
  uses `WIN32_MT_BUILD=ON` so its MSVC CRT is statically linked.
- The native build checks the executable's import table and fails if a separate
  MSVC CRT or Leptonica DLL remains required.
- Exact package copyright notices are copied into
  `build/windows/ocr-runtime/licenses/` from the installed vcpkg ports.
- The bundled OCR runtime contains a SHA-256 and size inventory for every
  executable, configuration file, language-data and license file.

The actual runtime notice inventory must be inspected from the Windows build
artifact for each release. Presence of a license file or an SPDX identifier is
not by itself legal clearance. Review each bundled binary/library's
copyright/redistribution terms and retain all required notices before
distributing the installer.


## Pyidaungsu test-corpus fonts (not runtime fonts)

The OCR regression corpus includes unmodified Pyidaungsu 2.5.3 Regular, Bold
and Numbers TTFs in \`tests/assets/ocr/fonts\`. The font metadata contains the
MCF copyright statements (2014/2016) and identifies Pyidaungsu as an MCF
trademark. The official Myanmar Unicode Migration font page states that
Pyidaungsu is licensed under SIL Open Font License 1.1. The source repository,
font object identifiers, attribution and full OFL text are preserved beside
the test files. These fonts are used only to generate CI OCR reference images;
they are not yet copied into the installed application's runtime.
