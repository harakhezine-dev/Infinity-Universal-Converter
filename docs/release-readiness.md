# IUC release-readiness plan

## Release promise

The public Windows release must be a self-contained, offline-first installation.
A normal user must not have to find, install, configure, or add a converter engine
to PATH manually. The installer must include the application runtime, supported
engines, native libraries, language data, required fonts, and redistribution
notices. No engine may download code, models, or language packs at first launch.

This plan is the release gate source of truth. A feature is not considered
supported merely because its format appears in a picker or documentation.
Every supported workflow must have engine-level tests, real-file integration
tests, packaged-application tests, and Windows client acceptance evidence.

## Gate 0 — scope, feature matrix and resource contract

- [x] Version the 3.0.0 feature contract in
      [support-matrix.md](support-matrix.md), including supported input/output
      pairs, exact operations, detection-only formats and explicit exclusions.
- [x] Separate implemented workflows from implemented-but-not-accepted OCR
      workflows and features excluded from 3.0.0. Do not equate code presence
      with production/release support.
- [x] Record engine-level input, page, pixel, row, column, archive, output and
      timeout ceilings, plus the 1 GiB per-job combined-input limit.
- [x] Set one shared UI batch ceiling of 51 files across Image, PDF, Office and
      OCR workspaces; enforce it in the Image workspace as well as the other
      workspaces and cover the boundary with a GUI regression test.
- [x] Document local/offline operation, one-slot conversion execution,
      cancellation checkpoints, failure behavior, staged output publication,
      collision-safe names and Windows no-overwrite behavior.
- [x] Document crash recovery and History scope, retention bounds, sensitive
      metadata fields and features intentionally excluded from 3.0.0.
- [x] Maintain a deterministic, versioned OCR regression fixture at
      tests/assets/ocr/corpus.json with pinned Pyidaungsu Regular, Bold and
      Numbers assets; explicitly state that the synthetic fixture is not
      real-document accuracy acceptance.
- [x] Add tests/unit/test_support_matrix.py to compare the published
      resource ceilings with implementation constants and guard explicit
      format exclusions and pending-acceptance wording against documentation drift.

**Acceptance:** the versioned matrix agrees with the engine/UI implementation;
batch, format and resource boundaries have regression coverage; no unsupported
format/operation is advertised. Production acceptance of representative OCR,
Windows clients, security, redistribution and signing remains assigned to the
later gates rather than being implied by Gate 0.

## Gate 1 — filesystem and document security

- [x] Source inputs are validated and copied into per-job snapshots.
- [x] Symlink, reparse-point, special-file, duplicate/hard-link and input/output
      alias checks exist in the current architecture.
- [x] POSIX publication uses pinned directory descriptors and atomic rename
      primitives.
- [x] Windows publication uses pinned file/directory handles, native file
      identities, reparse-point rejection and no-replace rename semantics. The
      rename is issued through `ntdll!NtSetInformationFile` with
      `FileRenameInformation` (information class 10), because the Win32
      `SetFileInformationByHandle` wrapper returned `ERROR_INVALID_PARAMETER`
      for a non-NULL `RootDirectory` on the tested Windows runner. The NT API
      dependency is intentionally fail-closed and requires continued OS-version
      regression testing; it is not a promise of compatibility with every
      Windows filesystem/provider.
- [x] Windows CI regression tests pass for pinned-directory publication,
      existing-destination preservation, parent-directory replacement and
      parent-identity mismatch on the hosted Windows runner.
- [x] Windows CI regression coverage passes for staged-file substitution,
      staged-file reparse-point rejection and destination-parent reparse-point
      rejection on the hosted Windows runner.
- [x] Extend hosted Windows CI coverage to access-denied/locked input
      files and locked output directories; verify reparse-point substitution
      during input open is rejected by a native no-reparse handle.
- [x] Use native no-reparse Windows handles for input opens and existing-output
      fingerprint reads; POSIX continues to use no-follow descriptor opens.
- [x] Add explicit ZIP entry-count, member-size, total-expanded-size, XML-part,
      output-size, malformed-ZIP and malformed-XML tests for Office containers.
- [x] Add PDF page-count and pre-parser input-byte limit tests; add Pillow
      decompression-bomb tests for Image and OCR plus an OCR input-byte limit test.
- [x] Verify snapshot files are uniquely named and private on POSIX, and test
      partial-snapshot cleanup diagnostics. Output/input workspace cleanup
      failures are logged with their exact path and do not mask the original
      conversion failure or misreport an already-published output as failed.
- [x] Perform a focused source review of path handling, native Windows APIs,
      process spawning and plugin lifecycle. OCR is the only built-in process
      launcher; it uses the absolute bundled executable, shell=False, a
      restricted environment, timeout and cooperative termination. Plugins
      are explicitly registered trusted objects; no automatic plugin discovery
      or arbitrary module loader is enabled.
- [ ] Validate the native Windows paths/publication code on additional
      supported Windows 10/11 client devices and filesystem providers. Hosted
      Windows CI is not a substitute for that client matrix.

**Acceptance:** every security-sensitive publication test passes on Windows and
POSIX; failures leave source files and unrelated user data unchanged.

## Gate 2 — bundled engine and runtime completeness

### Current baseline

The existing Windows bundle already includes Python/PyInstaller runtime,
PySide6 Essentials and its Qt runtime, Pillow, pypdf, cryptography, cffi,
pycparser, pypdfium2 and PDFium. It has packaged smoke tests for raster
conversion and selected PDF operations.

### Required engine plan

| Engine area | Target implementation | Bundled runtime requirement |
|---|---|---|
| Raster images | Pillow | Python wheel, image codecs/plugins, native DLLs |
| PDF structure | pypdf | Python wheel and dependencies |
| PDF rendering | pypdfium2 | PDFium DLL, bindings and notices |
| DOCX | Built-in bounded OOXML structural text extraction | Python standard library only; no extra Office engine payload |
| XLSX | Built-in bounded worksheet/shared-string extraction to CSV/TSV/Markdown/ZIP | Python standard library only; no extra Office engine payload |
| PPTX | Built-in presentation-order slide text extraction | Python standard library only; no extra Office engine payload |
| Office fidelity / Office-to-PDF | Isolated LibreOffice headless engine | Pinned Windows distribution, all runtime DLLs, fonts and notices |
| TXT / CSV / Markdown | Built-in Python codecs and parsers | No external converter process |
| OCR English | Tesseract LSTM | Tesseract, Leptonica/native DLLs, eng model |
| OCR Myanmar | Tesseract LSTM | Tesseract, Leptonica/native DLLs, mya model and Myanmar font coverage |
| Searchable PDF | Local PDF render + OCR text layer | OCR engine, shaping/font support, PDF writer and language data |

Tesseract's official model repositories provide mya.traineddata and
eng.traineddata; the model and engine versions must be pinned together and
validated against a Myanmar/English golden corpus. Model availability does
not prove satisfactory recognition quality.

LibreOffice is a candidate for layout-preserving Office conversion, not yet an
approved dependency. Its Windows distribution size, startup latency, profile
isolation, macro/link security, licensing obligations and unattended process
lifecycle must be tested before selection. The Python OOXML libraries provide
structural read/write operations, not a replacement for Microsoft Office's
layout/rendering engine.

### Packaging requirements

- [ ] Pin every engine and native component to an exact version and source.
- [ ] Build/download engine payloads only in CI; verify upstream SHA-256 before
      packaging; do not fetch payloads on the user's first run.
- [ ] Place engines under an application-owned runtime directory. Resolve
      executables and DLLs by absolute app-relative paths, never by ambient PATH.
- [ ] Use least-privilege subprocess options, timeouts, sanitized environment,
      private profiles/temp folders, process-tree cancellation and bounded logs.
- [ ] Disable macros, external links, remote templates, external entities and
      network access in document-processing subprocesses.
- [ ] Bundle eng and mya models plus Myanmar font assets and configuration
      data; display model/font versions in diagnostics. The packaging branch now
      prepares a pinned Pyidaungsu runtime font directory and integrity manifest;
      verify the produced frozen artifact and clean-machine behavior before
      closing this gate.
- [ ] Include Pyidaungsu 2.5.3 Regular, Bold and Numbers as the first-priority
      Myanmar font family, load them inside the Qt application without installing
      system fonts, and verify number glyph rendering. The implementation now
      registers the three pinned font faces in the Qt process and copies OFL 1.1
      and attribution notices. Windows packaged rendering, fallback behavior,
      and redistribution review remain required.
- [ ] Do not silently fall back to a system-installed engine. If a required
      bundled payload is missing or corrupt, fail with a repairable diagnostic.
- [ ] Include native dependency inventory, SHA-256 manifest and notices for
      every bundled engine.
- [ ] Add frozen-application tests proving each engine works with an empty PATH,
      no Python/Office/Tesseract installed, and network disconnected.

**Acceptance:** install on a clean machine and run all advertised operations
without separately installing Python, Qt, Office, LibreOffice, Tesseract,
Ghostscript, language models, fonts or other engine prerequisites. If the
chosen architecture still requires any of these separately, the gate remains
open.

## Gate 3 — complete conversion workflows and persistence

- [x] Implement bounded offline text operations with Python standard library:
      TXT-to-Markdown, TXT-to-CSV, Markdown-to-TXT, CSV-to-TXT (tab-separated)
      and CSV-to-Markdown. These operations use UTF-8, input/row/column/output
      limits and cooperative cancellation; arbitrary round-trip conversion is
      not claimed.
- [x] Implement and test bounded DOCX/PPTX text extraction and XLSX
      worksheet extraction to TXT/Markdown/CSV/TSV/CSV-ZIP using Python's
      standard library. ZIP/XML paths, macros/embedded objects, DTD/entities,
      expansion size, cell counts, duplicate references, output overwrite,
      CSV formula injection and cancellation are covered by tests.
- [ ] Implement layout-preserving DOCX/XLSX/PPTX conversion and Office-to-PDF
      using a separately selected and bundled rendering engine; preserve or
      explicitly warn about images, charts, fonts, formulas, animations and
      unsupported document structures.
- [x] Implement PDF merge, split, page extraction, image conversion,
      lossless structural optimization and encrypted PDF input with explicit
      resource limits. PDF rewrite limitations are documented.
- [x] Build the pinned Tesseract 5.5.5 x64 runtime using static Leptonica and
      the static MSVC CRT on the hosted Windows runner; verify both eng/mya
      traineddata hashes, the PDF/TXT config files, native import requirements,
      the runtime manifest, notices and frozen OCR smoke-test startup. Repeat
      this check for each release candidate.
- [x] Run the Pyidaungsu synthetic regression benchmark across PSM 3/4/6/11
      with CER/WER/runtime evidence; PSM 11 is the provisional starting
      selection for this fixed corpus.
- [ ] Set release acceptance thresholds and review human-validated,
      representative railway/business scans. Record CER/WER, image-quality
      conditions, font coverage and known failure modes. Synthetic tests do not
      establish production recognition accuracy.
- [x] Implement bounded OCR of existing multi-page PDF files with page/DPI/
      pixel limits, per-page rendering, searchable-PDF page merging and source
      preservation. Unit tests exercise a two-page input and verify page count.
- [ ] Verify frozen Windows multi-page PDF OCR using a real two-or-more-page
      scanned PDF, including output page count/order, each page's Myanmar/English
      text layer and alignment/integrity on representative documents.
- [x] Add persistent job metadata history using a versioned local SQLite schema.
      Conversion options and passwords are intentionally excluded; interrupted
      running jobs are marked failed on next startup.
- [x] Add History UI browsing, terminal-record clearing, configurable
      record-count retention, individual terminal-record deletion and
      metadata-only CSV export. Active pending/running records cannot be deleted;
      export does not include document contents, OCR text or conversion options.
- [ ] Add age-based retention, filtering/search and expanded export/recovery
      validation.
- [x] Add OCR child-process cancellation and timeout termination with no
      partial output publication, covered by engine unit tests.
- [ ] Extend cancellation, crash recovery and large-batch stress testing across
      every converter and supported Windows client build.
- [x] Provide image/PDF batch processing, per-file queue status, progress and
      cooperative cancellation. Output opening/location actions and broader
      accessible error reporting remain to be completed.
- [ ] Complete end-to-end Myanmar Unicode/English UI validation and test
      Zawgyi/legacy encoding detection without silently rewriting user documents.

**Acceptance:** each supported operation has unit, integration, regression and
frozen-bundle tests. Known lossy behavior is disclosed before conversion.

## Gate 4 — licensing and redistribution

- [ ] The project owner selects and adds the root application LICENSE.
- [ ] Select the Qt/PySide6 distribution path (LGPLv3/GPLv3 compliance or
      commercial license) and document the evidence for that choice.
- [ ] Review the exact Qt modules, DLLs, plugins, PySide/Shiboken components,
      PDFium, Python wheels, LibreOffice, Tesseract, Leptonica, traineddata,
      fonts, icons and all transitive native components in the final bundle.
- [ ] Include required license texts, copyright notices, source-offer or
      relinking materials where required, and any additional redistribution
      conditions.
- [ ] Verify that bundled fonts and OCR models permit the intended redistribution.
- [ ] Have the final redistribution inventory reviewed by a qualified legal
      reviewer before public binary distribution.

**Acceptance:** the release has a chosen application license and a reviewed,
version-specific third-party compliance package. An SBOM or copied notice
file alone is not legal clearance.

## Gate 5 — supply chain, signing and release integrity

- [ ] Pin GitHub Actions by immutable commit SHA and review Dependabot updates.
- [ ] Build Windows artifacts only on supported Windows runners.
- [ ] Audit Python and native dependencies; generate runtime and build SBOMs.
- [ ] Verify all downloaded engine artifacts against pinned hashes and verify
      the final installation tree after packaging.
- [ ] Scan the complete installer and unpacked runtime with supported malware
      and native-binary analysis tools; review PyInstaller warnings.
- [ ] Obtain an approved Authenticode code-signing identity and protect the
      signing key in a managed secret/HSM service. Never put certificates or
      passwords in the repository.
- [ ] Sign the EXE, installer and relevant binaries; verify signatures and
      timestamping in CI.
- [ ] Generate SHA-256 checksums and a release manifest tied to the exact commit.
- [ ] Enable main-branch rules requiring pull requests, required CI checks and
      review; prohibit direct release from unreviewed feature branches.
- [ ] Prepare source ZIP, installer, portable ZIP, SBOM, notices, user guide,
      release notes and recovery/uninstall instructions.

**Acceptance:** every public binary is traceable to the reviewed commit, carries
a valid verified signature, and has a complete integrity/compliance manifest.

## Gate 6 — clean-machine and offline acceptance

- [ ] Windows 11 x64 clean VM/client: install, launch, update, repair, uninstall.
- [ ] Windows 10 x64 supported-build test environment: install and test only
      where the device/edition has an applicable supported security-update path.
- [ ] Confirm no Python, Microsoft Office, LibreOffice, Tesseract, Ghostscript
      or third-party converter is pre-installed on test machines.
- [ ] Disconnect networking before first launch and run every advertised
      conversion operation.
- [ ] Validate Unicode/Myanmar fonts, keyboard input, OCR output, searchable
      PDF text extraction and rendered glyphs.
- [ ] Test normal, encrypted, malformed, corrupt and large representative files.
- [ ] Test low disk space, low memory, read-only folders, long paths, non-ASCII
      paths, reparse points, locked files and concurrent output changes.
- [ ] Test repeated batches, cancellation, application crash/restart and
      persistent history recovery.
- [ ] Confirm install/upgrade/uninstall never deletes user documents,
      conversion outputs or retained application data.
- [ ] Record OS build, artifact SHA-256, test corpus versions, results and defects.

**Acceptance:** signed artifacts pass a documented Windows 11 clean-machine
and offline test suite. Windows 10 is an additional compatibility target only
while a tested and maintained OS security-update path exists.

## Gate 7 — release authorization

- [ ] All previous gates are closed or explicitly excluded from the release
      scope with owner approval.
- [ ] No critical/high security defect remains open.
- [ ] No unresolved licensing, source-license or binary-signing blocker remains.
- [ ] CI and Windows client evidence correspond to the exact release commit.
- [ ] Release notes list supported formats, known limitations and minimum OS.
- [ ] Owner approves merge, version tag and public release as separate actions.

**Release rule:** do not merge the stacked implementation PRs, create a release
tag, or ask the owner to install the application until the agreed release gates
are complete. Current Actions artifacts remain internal validation candidates.
