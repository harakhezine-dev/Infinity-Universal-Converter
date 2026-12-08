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
      process spawning and plugin lifecycle. Built-in Pillow, PDF/PDFium, OCR,
      OOXML and text engines execute through the fixed allow-listed worker
      process boundary documented in [native-worker-isolation.md](native-worker-isolation.md).
      Windows worker assignment to a Job Object is fail-closed and occurs
      before the child is authorized to import or execute an engine. The OCR
      worker retains its separately bounded Tesseract child-process controls.
      Plugins remain explicitly registered trusted objects and are not selected
      by the built-in worker entry point; arbitrary module discovery is disabled.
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
| Office fidelity / Office-to-PDF | Explicitly excluded from 3.0.0; future separately scoped version | No LibreOffice payload is required or advertised in this release scope |
| TXT / CSV / Markdown | Built-in Python codecs and parsers | No external converter process |
| OCR English | Tesseract LSTM | Tesseract, Leptonica/native DLLs, eng model |
| OCR Myanmar | Tesseract LSTM | Tesseract, Leptonica/native DLLs, mya model and Myanmar font coverage |
| Searchable PDF | Local PDF render + OCR text layer | OCR engine, shaping/font support, PDF writer and language data |

Tesseract's official model repositories provide mya.traineddata and
eng.traineddata; the model and engine versions must be pinned together and
validated against a Myanmar/English golden corpus. Model availability does
not prove satisfactory recognition quality.

Layout-preserving Office conversion and Office-to-PDF are explicitly excluded
from 3.0.0. The bounded OOXML engine extracts document/slide text and worksheet
data; it does not reproduce Office layout or render pages. LibreOffice is not
a current runtime dependency. Any future rendering-engine selection, including
LibreOffice, belongs to a future separately scoped version and must not be
silently implied by the current 3.0.0 support matrix.

### Packaging requirements

- [x] Pin the current runtime engine packages by exact versions in
      `pyproject.toml`, pin the PyInstaller build version in the Windows
      workflow, and pin Tesseract, vcpkg, traineddata source commits and
      Pyidaungsu font Git blob IDs.
- [x] Fetch native/model/font payloads during CI packaging only; verify the
      pinned upstream source/blob identifiers before bundling and never fetch
      runtime payloads on first launch. PyPI wheels are version-pinned; a
      package-lock file with upstream wheel SHA-256 hashes remains a supply-chain
      hardening item for Gate 5.
- [x] Embed runtime dependencies in the frozen application and place OCR
      executables/models/configuration under the app-owned `_MEIPASS/ocr_runtime`
      directory. Tesseract is resolved by absolute app-relative path; the
      application does not search ambient PATH or download a replacement.
- [x] Use `shell=False`, an allowlisted child environment, private temporary
      workspace, bounded timeout/output and process-tree cancellation. Windows
      uses a kill-on-job-close Job Object; POSIX uses a dedicated process group.
- [x] The supported Office engine is an in-process, standard-library OOXML
      extractor; it does not launch Office/LibreOffice or fetch remote content.
      It rejects macros, ActiveX/OLE embeddings, external relationships, unsafe
      XML declarations and unsafe ZIP entries. Layout-preserving rendering is
      out of 3.0.0 scope.
- [x] Bundle the pinned `eng`, `mya` and `osd` data, PDF/TXT configs and
      Pyidaungsu 2.5.3 Regular/Bold/Numbers runtime fonts. The package OCR report
      records the Tesseract/model variants and font version/faces.
- [x] Load all three Pyidaungsu faces inside the Qt process with integrity
      checks and no Windows system-font installation; the frozen smoke test
      renders Myanmar Regular/Bold text, mixed English/Myanmar text and Myanmar
      numerals.
- [x] Missing/corrupt font data is logged and a visible MainWindow status
      diagnostic instructs the user to repair/reinstall IUC. A missing/corrupt
      Tesseract runtime fails closed with an actionable conversion error.
- [x] Inventory every frozen runtime file, native `.dll/.exe/.pyd` binary and
      packaged license notice in `iuc-runtime-manifest.json`; verify the exact
      installed file set and SHA-256 digests after installation.
- [x] Run frozen-package conversion smoke tests with empty PATH and verified
      Windows Firewall outbound BLOCK rules applied to both `IUC.exe` and its
      bundled `tesseract.exe`. Coverage includes the five raster codecs,
      PDFium/pypdf operations, DOCX/XLSX/PPTX extraction, TXT/CSV/Markdown,
      English/Myanmar OCR and two-page searchable-PDF OCR. The Windows runner
      itself has Python installed for building and verification, so this does
      not replace Gate 6 testing on a clean machine where Python/Office/
      Tesseract/Ghostscript are absent.

**Acceptance:** hosted Windows packaging must produce a self-contained runtime,
verify its exact file set/digests, and execute every current engine family with
empty PATH and the app/Tesseract network egress blocked. Clean-machine Windows
10/11 confirmation that no Python, Qt, Office, LibreOffice, Tesseract,
Ghostscript, models or fonts are separately required remains Gate 6 evidence.


### Latest Gate 2 hosted validation

- PR #4 exact head: \`f5da6fd03e8fd8072d008674389cc8a3723217882b696d5283dfad4008a032c2\`.
- [Ubuntu + Windows CI — run #356](https://github.com/harakhezine-dev/Infinity-Universal-Converter/actions/runs/47972373071): Ubuntu **430 passed, 14 skipped**; Windows **433 passed, 11 skipped**. Compilation, whitespace checks, OCR reference-corpus diagnostics and strict Python dependency audits passed; no known Python dependency vulnerabilities were reported.
- [Windows x64 packaging — run #600](https://github.com/harakhezine-dev/Infinity-Universal-Converter/actions/runs/47972373068): passed on the same PR #4 head. Tesseract runtime build, OCR fixture generation, license preparation, SBOM/audits, PyInstaller bundle, runtime file manifest, NSIS installer, offline install/launch/conversion/uninstall smoke tests and user-data preservation all passed.
- The run uploaded a temporary Windows validation artifact. This verifies the hosted Windows Server 2022 build path, not Windows 10/11 clean-client acceptance, Authenticode signing, malware clearance, legal redistribution approval or public release authorization.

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
- [x] Keep layout-preserving DOCX/XLSX/PPTX conversion and Office-to-PDF
      explicitly excluded from 3.0.0 and from the supported operation matrix.
      A future rendering engine must be selected and scoped separately, with
      native dependencies, fidelity, security, bundle size and redistribution
      reviewed before that future version advertises the feature.
- [x] Implement PDF merge, split, page extraction, image conversion,
      lossless structural optimization and encrypted PDF input with explicit
      resource limits. PDF rewrite limitations are documented.
- [x] Build the pinned Tesseract 5.5.5 x64 runtime using static Leptonica and
      the static MSVC CRT on the hosted Windows runner; verify eng/mya/osd
      traineddata hashes, PDF/TXT configs, native imports, OCR runtime manifest,
      notices and frozen OCR tests. The frozen package run also verifies the
      app-wide runtime file SHA-256 manifest and exact post-install file set.
- [x] Add a private, offline OCR corpus evaluator that runs images through the normal secure conversion service, reports per-case and pooled CER/WER/runtime metrics, validates bounded relative paths and consent declarations, and never publishes source images, ground truth or recognized text.
      Use docs/ocr-acceptance-protocol.md for the local real-document evaluation process.
- [x] Run the Pyidaungsu synthetic regression benchmark across PSM 3/4/6/11
      with CER/WER/runtime evidence; PSM 11 is the provisional starting
      selection for this fixed corpus.
- [ ] Set release acceptance thresholds and review human-validated,
      representative railway/business scans. Record CER/WER, image-quality
      conditions, font coverage and known failure modes. Synthetic tests do not
      establish production recognition accuracy. Follow the private local
      procedure in docs/ocr-acceptance-protocol.md; never add real railway or
      customer records to this public repository.
- [x] Implement bounded OCR of existing multi-page PDF files with page/DPI/
      pixel limits, per-page rendering, searchable-PDF page merging and source
      preservation. Unit tests exercise a two-page input and verify page count.
- [x] Strengthen the hosted synthetic multipage OCR regression with two
      distinct Myanmar reference scans, separate per-page CER/WER metrics,
      page-order comparison and page-dimension checks. This is synthetic
      regression coverage, not real-document acceptance.
- [ ] Validate frozen searchable-PDF OCR on consented, representative real
      scans: page count/order, Myanmar/English text on every page, visible text
      layer alignment, copying/searching and human review.
- [x] Add persistent job metadata history using a versioned local SQLite schema.
      Conversion options and passwords are intentionally excluded; interrupted
      running jobs are marked failed on next startup.
- [x] Add History UI browsing, terminal-record clearing, configurable
      record-count retention, individual terminal-record deletion and
      metadata-only CSV export. Active pending/running records cannot be deleted;
      export does not include document contents, OCR text or conversion options.
- [x] Add opt-in age-based history retention (zero disables it), status and
      text search filters, and user-triggered output/file-location actions.
      Age pruning applies only to terminal records; active jobs are preserved.
      Search is local and does not change stored history.
- [ ] Complete broader history export/recovery validation, including
      interruption, database backup/restore and retention-boundary review.
- [x] Add OCR child-process cancellation and timeout termination with no
      partial output publication, covered by engine unit tests.
- [ ] Extend cancellation, crash recovery and large-batch stress testing across
      every converter and supported Windows client build. Existing tests cover
      engine cancellation, worker cancellation-before-publish, late-cancel
      publication barriers and interrupted-history recovery; broader stress
      and physical-client validation remains open.
- [x] Provide image/PDF batch processing, per-file queue status, progress,
      cooperative cancellation and History output/folder actions. Broader
      accessible error reporting and client accessibility review remain open.
- [ ] Complete end-to-end Myanmar Unicode/English UI validation and test
      Zawgyi/legacy encoding detection without silently rewriting user documents.

**Acceptance:** each supported operation has unit, integration, regression and
frozen-bundle tests. Known lossy behavior is disclosed before conversion.

## Gate 3A — native engine worker isolation

- [x] Add a fixed built-in engine allow-list and disposable multiprocessing
      spawn workers; keep input snapshots, output staging, verification and
      publication in the parent ConversionService.
- [x] Apply POSIX address-space, CPU-time, file-size and descriptor limits.
- [x] Require Windows Job Object process-memory/CPU-time limits and
      kill-on-close; fail closed when Job Object creation/configuration/
      assignment fails, and hold the child behind a startup Event until
      containment is attached.
- [x] Add parent-side wall-clock timeout and cancellation termination, with
      process-tree cleanup; retain the OCR worker's nested Tesseract controls.
- [x] Bound JSON-compatible worker options and keep passwords out of command
      lines and persistent job history.
- [x] Add frozen-app multiprocessing freeze_support and unit/integration
      coverage for built-in child execution, timeout/cancellation paths,
      worker failures and PDF merge correctness/failure atomicity.
- [ ] Verify the frozen Windows EXE/installer actually starts a worker and
      completes conversions on the packaged runtime. The Windows packaging
      smoke test exercises ConversionService and therefore the worker path;
      record its successful exact-commit run before checking this item.
- [ ] Execute Windows-specific timeout, user cancellation, memory-limit
      exhaustion/fail-closed, and descendant-process cleanup tests against the
      real Job Object implementation. Mocked tests and generic process tests
      are not sufficient.
- [ ] Run PDF merge stress tests across multi-file/page-count and input-size
      boundaries, repeated batches, memory pressure, malformed/encrypted
      inputs, worker crash/timeout/cancellation and verify no partial output
      is published and temporary staging is recovered.
- [ ] Complete exact-commit Ubuntu/Windows CI and Windows frozen packaging
      evidence, then close the Gate 3 acceptance matrix in
      [gate-3-acceptance-matrix.md](gate-3-acceptance-matrix.md).

**Acceptance:** every item above has an exact commit, run URL, platform,
test result and artifact/log evidence. Hosted Windows Server evidence does
not replace clean Windows 10/11 client acceptance or later release gates.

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
