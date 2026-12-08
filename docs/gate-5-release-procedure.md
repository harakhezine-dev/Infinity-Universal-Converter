# Gate 5 — release integrity and Gate 4 completion procedure

This runbook supports the staged Gate 5 release-readiness gate. It does not
authorize merging pull requests or publishing a production release.

## Selected branch and PR sequence

1. Gate 3 remains PR #5, feature/gate-3-conversion-workflows.
2. Gate 4 remains PR #6, feature/gate-4-licensing.
3. Gate 5 is developed on feature/gate-5-release-integrity, based on Gate 4.
4. Review and validate each stacked PR in order. Do not merge a downstream
   PR before its base branch has been accepted and merged.

## Gate 5 validation products

The Windows workflow supports both 40-character SHA-1 and 64-character
SHA-256 Git object IDs. The exact identifier reported by GitHub Actions is
preserved consistently across provenance, runtime manifest, SBOM and release
manifest records.

The Windows workflow produces the following commit-bound records:

- python-install-report.json: pip resolved package/archive report.
- python-dependencies-hashed.lock: resolved external artifacts with SHA-256.
- python-build-artifacts.cdx.json: CycloneDX inventory of Python build wheels.
- python-build-provenance.json: source SHA and report digest.
- iuc-runtime-manifest.json: exact frozen file set and hashes.
- native-runtime.cdx.json: native PE files and SHA-256 values.
- native-license-review.csv: candidate license classifications for manual
  component-level review; not an automatic legal verdict.
- native-dependencies.json: dumpbin import relationships and unresolved DLLs.
- microsoft-defender-scan.json: scan report for the complete dist directory,
  including the frozen runtime, installer, portable package, project source
  ZIP and matching Qt corresponding-source ZIP. The scanner correlates Defender
  Operational Event 1000 (started) with 1001 (completed), treats 1002 (cancelled)
  as failure, and records malware detection Events 1006 and 1116 as detections.
- SHA256SUMS.txt and IUC-Release-Manifest.json: final asset hashes, release
  version and source commit identity.
- signing-attestation.json: tagged release builds only; includes signer
  thumbprint, timestamp service, signed file list and per-file digests.

The Qt LGPL source archive is uploaded as a separate Actions artifact to keep
the main Windows artifact below GitHub artifact download-size limits. An
Actions artifact is temporary; the exact matching archive must also be
attached to the corresponding official GitHub Release.

## Optional Authenticode signing

Code signing is optional for this project release policy. The Windows installer,
portable application and source archives may be distributed as an explicitly
unsigned release candidate when every other release gate is closed and the
owner has approved the unsigned distribution status.

The Windows packaging workflow signs tagged builds only when the repository
variable `IUC_ENABLE_CODE_SIGNING=true` is set and the required protected
certificate values are available. Otherwise signing is skipped and the
commit-bound release manifest records `signing_status: unsigned` and
`signing_required: false`. No certificate purchase or signing secret is
required for the unsigned path.

For a future signed release, use a valid public Code Signing certificate for
the legal publisher identity, preferably with managed HSM/remote key custody,
a trusted RFC3161 timestamp service and protected GitHub Environment secrets.
Never commit certificate material or private keys. Signed builds must include
a verified signing attestation; unsigned builds must not claim Authenticode
verification.

Unsigned Windows releases can display Unknown Publisher or SmartScreen
reputation warnings. The release notes must disclose this clearly. Users must
verify the published SHA-256 checksums and obtain files only from the official
GitHub release page. SHA-256 checksums, provenance, SBOMs, Defender scan,
native dependency review and legal approvals remain mandatory; code signing
does not replace any of them.

## Independent legal approval required

A qualified independent reviewer must examine the exact version-specific
binary inventory and licensing package, including Qt/PySide/Shiboken, PDFium,
Python wheels, Tesseract, Leptonica, traineddata, Pyidaungsu fonts, PyInstaller
bootloader exception, native DLLs, source-offer language, source bundle,
replacement/relinking procedure, installer notices and the applicable
jurisdiction.

Only after that review is completed may an authorized owner configure:

- IUC_LEGAL_REVIEW_APPROVED=true and IUC_LEGAL_REVIEW_RECORD_URL.
- IUC_NATIVE_LICENSE_MAPPING_VERIFIED=true and
  IUC_NATIVE_LICENSE_MAPPING_RECORD_URL.
- IUC_QT_RELINK_TEST_APPROVED=true and IUC_QT_RELINK_TEST_RECORD_URL.
- IUC_NATIVE_DEPENDENCY_REVIEW_APPROVED=true and
  IUC_NATIVE_DEPENDENCY_REVIEW_RECORD_URL.

Each URL must be HTTPS and point to the dated evidence record for the exact
release candidate. The release automation refuses to create even a draft
release unless every approval/evidence item is present. Do not use these
settings as a substitute for actual independent review.

## GitHub branch and release protection

The repository owner/admin must configure a main-branch ruleset in GitHub:

1. Require a pull request before merging to main.
2. Require at least one independent approving review.
3. Require the Ubuntu and Windows CI jobs and Windows packaging workflow.
4. Dismiss stale approvals when the PR head changes.
5. Block force pushes and branch deletion.
6. Protect version tags (v*) and restrict tag/release creation to authorized
   maintainers and the protected release environment.
7. Prevent a workflow on an unreviewed feature branch from publishing a
   release.

The currently inspected repository rulesets endpoint returned an empty list.
The API connection used here did not provide a branch-protection write action,
so these administrative controls remain owner/admin tasks in GitHub Settings.

## Gate 4 Windows replacement evidence

The automated packaging test replaces the installed Qt6Core.dll with a
byte-different PE file carrying an overlay marker, confirms that IUC loads
that file from its app directory, then restores the original binary and
verifies its original SHA-256. This verifies a replaceable file/load surface
on a hosted Windows Server 2022 runner only.

It is not a rebuilt, modified Qt implementation or ABI-level relinking test.
Before production release, repeat with a compatible modified Qt build on
supported Windows 10 and Windows 11 client machines, verify the library is
loaded, exercise the core UI/conversion workflows, ensure the installer/repair
path does not overwrite the replacement, and record OS builds and hashes.

## Remaining non-automatable work

The assistant cannot access the owner's HSM, run tests on a physical Windows 10/11 client, or obtain a lawyer's independent opinion. Physical client acceptance and independent legal review remain external gates; certificate procurement is optional under the unsigned-release policy.
