# Gate 6 — clean-machine and offline acceptance runbook

**Status:** preparation only. Gate 6 has not passed. This runbook must be executed against the exact reviewed release candidate (signed or explicitly unsigned) after Gate 4 and Gate 5 external blockers are closed.

## Entry criteria

Do not use an unreviewed Actions validation artifact as a release candidate. Gate 6 execution requires:

- Gate 4 exact Qt/PySide/Shiboken and native dependency license mapping, GPL-only module resolution, compatible modified-Qt client relinking evidence and independent legal approval.
- Gate 5 completed Defender scan, native import review, source/provenance/SBOM review, exact checksum manifest and protected release environment. Authenticode signing is optional; the candidate must clearly record whether it is signed or unsigned.
- A versioned installer, portable package, project source archive and matching Qt LGPL corresponding-source archive built from the same reviewed source commit.
- Two disposable clean x64 test environments: Windows 11 and a supported Windows 10 build with documented applicable security-servicing coverage. Never use a primary production workstation or real railway/customer data.

A successful hosted Windows Server 2022 job is not a substitute for either client environment.

## 1. Freeze and identify the candidate

1. Download the installer, portable archive, source archive, Qt source archive, runtime manifest, release manifest, SBOMs, native import report, Defender report and checksums from the same candidate.
2. Verify every SHA-256 value before copying the candidate to the test machine.
3. Confirm all artifacts identify the same version and source commit.
4. Record the installer and Qt source archive hashes in the evidence record.
5. Record Authenticode status before installation. If signed, verify the publisher and trusted timestamp; stop on any invalid signature. If unsigned, record the unsigned status and acknowledge that Windows may display Unknown Publisher or SmartScreen reputation warnings. Verify the SHA-256 checksum regardless.

## 2. Prepare genuinely clean machines

- Create fresh disposable VM snapshots or dedicated test devices. Record Windows edition, version, build, architecture, device/VM identifier and snapshot ID.
- Confirm no Python, Microsoft Office, LibreOffice, Tesseract, Ghostscript or third-party converter is installed.
- Confirm no previous IUC installation or user profile state can influence the test.
- The preflight helper checks PATH commands and uninstall registry entries; it cannot prove that every portable or unregistered application is absent. Manually inspect installed-program lists and common application directories as part of the clean-machine evidence.
- Keep the exact test corpus local and non-sensitive. Prefer synthetic Myanmar/English documents; do not upload real operational records to this public repository.
- Disconnect physical networking before first launch. A firewall block rule is useful supplementary evidence but is not equivalent to a disconnected network.
- Run scripts/prepare_gate6_evidence.ps1 before installation. The helper records OS, candidate hash/signature, detected prerequisites and offline state. It is only a preflight check and does not execute or pass the acceptance suite.

Example:

~~~powershell
New-Item -ItemType Directory -Force C:\IUC-Gate6-Evidence | Out-Null
$installer = "C:\IUC-Candidate\IUC-Setup-3.0.0.exe"
$hash = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash
$publisherThumbprint = "<approved publisher certificate thumbprint from the release record>"
.\scripts\prepare_gate6_evidence.ps1 -InstallerPath $installer -ExpectedInstallerSha256 $hash -ExpectedSignerThumbprint $publisherThumbprint -EvidenceDirectory C:\IUC-Gate6-Evidence
~~~

For Windows 10, supply a verified HTTPS evidence URL for the applicable servicing path. Do not assume that every Windows 10 edition/build remains supported.

## 3. Install and first-launch offline

On each OS independently:

- Install per-user without elevation unless Windows policy genuinely requires it.
- Record installer exit code, install location, shortcuts, Start Menu entry and installed version.
- Keep networking disconnected from before installation through first launch and the complete conversion run.
- Launch IUC; verify no runtime, Qt plugin, missing DLL, font or engine download prompt appears.
- Confirm the application opens with its default user profile and that no engine/model/font setup is requested.
- Confirm Help > Open Source Licenses and the installed third-party notices are accessible.

## 4. Exercise every advertised 3.0.0 operation

Use the exact docs/support-matrix.md operation list for the tested candidate. For every advertised input/output pair:

- Use valid, encrypted/password-protected where supported, malformed, corrupt and boundary-size samples.
- Check output content and openability with an independent reader where practical.
- Verify collision handling, no unintended overwrite, correct output naming and source preservation.
- Test Unicode and non-ASCII paths, including Myanmar filenames and nested directories.
- Record operation ID, input fixture ID/hash, output hash, result, duration and defect reference. Do not place document contents or recognized text in the evidence report.

Do not mark excluded layout-preserving Office conversion or Office-to-PDF as supported or tested.

## 5. Myanmar and OCR acceptance

- Verify Pyidaungsu Regular, Bold and Numbers glyph rendering, mixed English/Myanmar UI, keyboard input, copy/paste and text selection.
- Run the approved synthetic regression fixtures and a separately approved, consented, redacted representative corpus.
- Record per-case and pooled CER/WER against human-reviewed ground truth, PSM, runtime, image quality, font coverage and known failure modes.
- For searchable PDF, verify page count/order, visible glyphs, text-layer alignment, copy/search behavior and human review on every page.
- Check Zawgyi/legacy text detection behaviour. The application must not silently rewrite source documents.
- Do not define a passing OCR threshold after seeing the results. Approve thresholds before the acceptance run and record who approved them.

## 6. Reliability, security and data preservation

Test at minimum:

- Low disk space and low memory; confirm safe, actionable failure and no partial publication.
- Read-only folders, access-denied and locked files, long paths, non-ASCII paths and reparse-point/symlink inputs.
- Concurrent output creation/change and existing-output collisions.
- Repeated mixed-format batches, progress reporting, cancellation at multiple stages and restart after forced application termination.
- History recovery, retention boundaries, backup/restore and metadata privacy.
- Upgrade over a prior supported IUC version, repair only if the installer actually offers it, and uninstall.
- Confirm uninstall never removes source documents, conversion outputs or retained user data.

## 7. Evidence and decision

Create one evidence package per OS containing:

- Preflight JSON and completed manual test matrix.
- OS edition/build/architecture and test-machine/snapshot identifier.
- Exact installer, portable/source/Qt-source hashes and source commit.
- Authenticode status (valid signed or unsigned), signature/timestamp verification output when signed, and Defender report references.
- Test corpus version and fixture hashes (no sensitive document contents).
- Per-operation results, OCR metrics, screenshots where useful, defects and severity.
- Upgrade/uninstall/data-preservation results and final runtime-manifest verification.
- Tester, date, independent reviewer and sign-off.

The evidence must be retained in a controlled private location. Publish only non-sensitive summaries and evidence references.

## Acceptance decision

Gate 6 passes only when the exact reviewed candidate (signed or explicitly unsigned) completes the full documented suite on Windows 11 and the explicitly supported Windows 10 target, with networking disconnected before first launch, no separately installed converter engines, no unresolved critical/high defects, disclosed signing status and verified preservation of user data.

A preflight pass, a hosted CI pass, or one successful conversion is not Gate 6 acceptance. Any defect requires a focused fix, a new exact-commit build and rerunning all affected prior gates plus the relevant Gate 6 regression suite.
