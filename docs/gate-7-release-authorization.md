# Gate 7 — release authorization runbook

**Status: preparation only.** Creating this runbook does not mean Gate 7 has passed,
and it does not authorize merging, tagging, creating or publishing a release.
Gate 7 cannot be executed until Gates 0–6 are closed or explicitly excluded
from the release scope with the owner's recorded approval.

## 1. Entry criteria

Before requesting Gate 7 authorization, the release owner and reviewers must
confirm all of the following against one frozen release commit:

- Gates 0–3: the versioned support matrix, security boundaries, bundled
  runtimes, advertised conversion workflows, tests and documentation are
  complete. Excluded operations remain explicitly excluded.
- Gate 4: independent legal review and independent legal approval are complete for the exact release
  inventory; Qt/PySide/Shiboken LGPL obligations, corresponding source,
  replacement/relinking rights, native dependencies, notices and all other
  redistribution terms are resolved. GPL-only components are excluded or
  separately resolved.
- Gate 5: exact-commit build provenance, dependency lock/hashes, SBOMs,
  native import/license inventories, complete runtime file manifest,
  Microsoft Defender scan, SHA-256 checksums and Qt LGPL corresponding-source
  archive have been reviewed. No unresolved critical/high security or
  integrity issue remains.
- Gate 6: the same exact candidate has passed the documented offline clean
  machine acceptance on Windows 11 and the explicitly supported Windows 10
  target. Evidence records include OS build, source commit, artifact hashes,
  complete operation matrix, Myanmar/OCR evaluation, data-preservation and
  uninstall results.
- All approval evidence URLs identify dated, controlled records for the exact
  candidate. Synthetic or redacted OCR evidence is used; real railway/customer
  records are not placed in the public repository.

A hosted CI pass, successful installer build, preflight report or single
conversion is not a substitute for Gate 6 client acceptance.

## 2. Signing disclosure

Authenticode signing is optional under the approved project policy. The release
manifest must state either `signed-and-verified` with its valid attestation,
or `unsigned` with `signing_required: false`.

For unsigned releases, the release notes must disclose that Windows may show
Unknown Publisher or SmartScreen reputation warnings. SHA-256 verification,
source provenance, SBOMs, malware scanning, legal clearance and owner approval
remain mandatory. An unsigned build must never be described as signed or
publisher-verified.

## 3. Freeze the release candidate

1. Select one exact source commit after all required PRs have been reviewed and
   merged by the owner.
2. Confirm the version in `pyproject.toml`, the version tag and the source
   commit are consistent.
3. Build the installer, portable package, complete source archive and matching
   Qt LGPL corresponding-source archive from that commit.
4. Confirm the release manifest, runtime manifest, SBOMs, provenance,
   Defender report and SHA256SUMS all identify the same source and asset set.
5. Verify every checksum independently after downloading the artifacts.
6. Confirm the installer and portable package have passed the exact Gate 6
   Windows client matrix. Do not substitute a newer or older build.

Any source change after candidate freeze invalidates the candidate evidence
and requires a new exact-commit build plus rerunning affected gates.

## 4. Owner authorization — separate decisions

The following are distinct owner-controlled actions. Approval of one does not
imply approval of the others:

1. **Merge authorization:** approve each stacked implementation PR in order
   only after its base PR is accepted and all required checks/reviews pass.
2. **Tag authorization:** approve creation of the exact version tag pointing
   to the reviewed release commit. Never move or overwrite an existing tag.
3. **Public publication authorization:** inspect the automatically generated
   GitHub Draft Release and every attached asset, then explicitly publish it.

The assistant and automation may prepare evidence and create a draft candidate
only when the configured checks pass. They must not merge PRs, create or move
version tags, or publish a public release without explicit owner approval.

## 5. Final review checklist

- [ ] Gates 0–6 are closed or have an explicit owner-approved scope exclusion.
- [ ] No open critical/high security, data-loss, conversion-integrity or
      supply-chain defect remains.
- [ ] Independent legal review and all version-specific licensing approvals
      are recorded.
- [ ] Windows 10/11 clean-machine and offline evidence matches the exact
      release candidate commit and hashes.
- [ ] Release manifest, checksums, provenance, SBOMs, Defender scan and native
      dependency/license inventories have been independently reviewed.
- [ ] Qt LGPL corresponding-source archive and required notices are attached.
- [ ] Signed/unsigned status is correct and clearly disclosed.
- [ ] Release notes include supported formats, exclusions, known limitations,
      minimum supported Windows version, installation/uninstall guidance and
      unsigned warning where applicable.
- [ ] GitHub main-branch ruleset, required checks/reviews, protected tags and
      release permissions are configured and verified by a repository admin.
- [ ] Owner separately approves merge, tag creation and public publication.

## 6. Release decision record

Retain the following in a controlled private location:

- Product version and exact source commit.
- Installer, portable, source and Qt source archive SHA-256 values.
- Gate 0–6 evidence references and reviewer identities/dates.
- Security issue disposition and remaining known limitations.
- Legal/redistribution approval reference.
- Authenticode status and unsigned disclosure acknowledgement, if applicable.
- Separate owner approvals for merge, tag and public publication.
- Final GitHub Release URL and publication timestamp.

Do not store private signing material, credentials, customer files or real
railway operational records in this record or the public repository.

## Acceptance decision

Gate 7 passes only when every checklist item is evidenced for the same release
candidate and the owner has explicitly approved the separate merge, tag and
publication actions. Until then, all PRs remain draft and all build artifacts
remain internal validation candidates.
