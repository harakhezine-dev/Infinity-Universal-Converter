# Offline OCR Runtime

## Scope

The application OCR engine performs local raster-image-to-UTF-8-text and
raster-image-to-searchable-PDF conversion. It uses the Tesseract executable
and language data packaged inside the Windows application. The installed
application must not download executables, language models or runtime
components.

The image OCR interface supports PNG, JPEG, WEBP, BMP and TIFF input with
\`eng\`, \`mya\` or \`eng+mya\` language selection. Existing multi-page PDF OCR and
representative Myanmar document accuracy validation remain separate release
gates.

## Pinned Windows x64 build inputs

The Windows packaging builder is \`scripts/build_ocr_runtime.ps1\`.

- Tesseract: 5.5.5, source commit
  \`4292f6890aa86ef64eba32090358f40f69dd6d28\`.
- vcpkg: pinned commit
  \`0e54c56a29db185d784a3afeb864b8ca822c1866\`.
- vcpkg triplet: \`x64-windows-static\`.
- Leptonica: built using static library linkage and the static MSVC CRT.
- Tesseract: built with \`WIN32_MT_BUILD=ON\`, which selects the static MSVC CRT
  for the executable.
- tessdata_fast: commit
  \`87416418657359cb625c412a48b6e1d6d41c29bd\`.
- English model Git blob:
  \`bbef4675053b5b468cdb477053e28b1c698ba08e\`.
- Myanmar model Git blob:
  \`cf28ddca604dc7f46bc34f2f4c6a193a0706c03b\`.

The native build checks the source/model revisions, the installed Tesseract
version and the presence of both language models. It copies Tesseract's
\`configs\` and \`tessconfigs\` directories into the bundled \`tessdata\` tree.
The \`configs/pdf\` file is essential for searchable-PDF output; \`configs/txt\`
is retained for normal text output.

The build inspects \`tesseract.exe\` with \`dumpbin /DEPENDENTS\` and fails if the
binary still imports a separately installed MSVC CRT or Leptonica DLL. This
prevents the installed application from relying on a machine-wide Visual C++
Redistributable or a manually installed Leptonica runtime.

## Runtime inventory and integrity

The build produces \`build/windows/ocr-runtime/runtime-manifest.json\`. It
contains pinned source revisions, the static vcpkg triplet, language list, and
SHA-256 plus file size for every runtime file. The application checks the
manifest version/architecture, exact file set, required language files and
every recorded hash before launching Tesseract. Unexpected files, missing
files, links/reparse points, special files and hash mismatches fail closed.

The PyInstaller package maps the directory to \`_MEIPASS/ocr_runtime\`. The
installer and portable bundle must include the complete directory, including
configuration files, manifest and license notices.

## Process and input safety

- The service provides a private input snapshot; the OCR engine makes an
  additional private copy and validates its image signature before use.
- Input size, pixel count, output size, accepted languages and page-segmentation
  modes are bounded.
- EXIF orientation is applied and the image is normalized to a metadata-free
  PNG with a white background before OCR.
- Tesseract is started by absolute executable path, without a shell, with a
  restricted environment and private working directory.
- Cancellation terminates the OCR child process; a timeout terminates/kills it.
- OCR output is UTF-8 text or a one-page searchable PDF and is created
  exclusively. Existing output files are never overwritten.
- The runtime resolver never attempts an online download.

## Validation required before release

- [ ] Build the pinned static-CRT runtime successfully on the Windows runner.
- [ ] Verify Tesseract 5.5.5 and both \`eng\`/\`mya\` data files.
- [ ] Verify \`configs/pdf\` is present and the frozen \`IUC.exe\` makes a
      searchable PDF offline.
- [ ] Verify the native executable does not import an external MSVC CRT or
      Leptonica DLL.
- [ ] Verify an installed application works without network access and without
      a machine-wide Visual C++ Redistributable.
- [ ] Test Burmese and mixed-language samples from a representative document
      corpus and record accuracy/limitations.
- [ ] Review actual redistributable license inventory.
- [ ] Implement and validate OCR of existing multi-page PDF files separately.

A green Python unit-test run alone does not mean the native Tesseract runtime,
frozen application or OCR recognition quality has been validated.
