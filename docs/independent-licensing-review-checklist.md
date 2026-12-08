# Independent legal and redistribution review — IUC 3.0.0

**Purpose:** prepare a version-specific review request for a qualified independent software-licensing lawyer or qualified legal reviewer.

**Status:** checklist/template only. It is not legal advice, an opinion, or proof of compliance. The reviewer must examine the actual binary package and corresponding-source materials before approving redistribution.

## 1. Requested decision

Please review whether the exact Infinity Universal Converter Windows x64 3.0.0 distribution can be offered with:

- Proprietary licensing for original application code and application materials.
- LGPL-3.0-only licensing option for the exact eligible PySide6-Essentials 6.12.1, Shiboken6 6.12.1 and Qt 6.12.1 components actually distributed.
- Any GPL-only Qt modules or separately licensed dependencies identified in the final binary inventory.
- A PyInstaller one-folder distribution with separate Qt shared libraries.
- The corresponding Qt/PySide/Shiboken source archive and written source-offer materials included with each matching release.
- Installation instructions and a demonstrated recipient path to replace/modify LGPL-covered shared libraries.

Please identify any additional notice, source, relinking, installation-information, distribution, retention, or contract requirements that apply to the relevant distribution channel and jurisdictions.

## 2. Exact materials to provide

Do not send only the source repository. Provide an immutable review package containing:

- IUC 3.0.0 installer, portable ZIP and exact SHA-256 values.
- Full source commit ID and release manifest.
- Authenticode signing attestation and signer certificate details (never send a private key or PFX).
- iuc-runtime-manifest.json with hashes for every runtime file.
- qt-runtime-inventory.json listing Qt DLLs, plugins, PySide extensions and Shiboken extensions.
- native-runtime.cdx.json and native-license-review.csv.
- native-dependencies.json from the Windows native import inspection.
- THIRD_PARTY_NOTICES.md, all bundled LICENSE/COPYING/NOTICE files and the root Proprietary Application License.
- Full LGPLv3 text, Qt/PySide license selection notice and corresponding-source offer.
- IUC-Qt-LGPLv3-Corresponding-Sources-6.12.1.zip, its manifest and SHA-256.
- Windows 10/11 Qt replacement/relinking acceptance records, including modified library build source diff, toolchain, before/after hashes and loaded module evidence.
- Installer/update/uninstall test reports and any exclusions or runtime limitations.

The reviewer should be able to match every reviewed artifact to the same IUC version and source commit.

## 3. Component-level questions

### Qt / PySide / Shiboken
- Confirm the licensing options available for the exact PySide6-Essentials and Shiboken wheels.
- Determine the precise Qt modules, plugins and transitive components represented by every shipped DLL/PYD.
- Identify any GPL-only or other restricted Qt components. Confirm they are not inadvertently covered by the project's LGPL selection.
- Confirm that the actual Qt libraries are dynamically replaceable/relinkable in the final one-folder distribution.
- Review corresponding-source completeness, exact version matching, source modifications, build scripts and source-offer duration/wording.
- Review the user's practical ability to replace libraries and run the resulting application, including installation and update mechanisms.

### Other bundled dependencies
Review the exact distributions and bundled files, including as applicable:

- Python and Python native extension modules.
- PyInstaller bootloader and its exception/notice requirements.
- PDFium and pypdfium2-bundled native dependencies.
- Tesseract, Leptonica, traineddata and their native dependencies.
- Pyidaungsu regular/bold/numbers fonts and OFL notices.
- Icons, SVG artwork and any other third-party media/assets.
- Every native DLL import that the automated report could not classify.

Do not treat the SBOM, a package metadata field, a filename heuristic or an automated scan as a legal conclusion.

## 4. Proprietary application license compatibility

Review whether the root LICENSE:

- Clearly identifies only original IUC materials as proprietary.
- Grants the intended binary use permission.
- Preserves all non-waivable statutory rights.
- Explicitly excludes third-party components from proprietary restrictions.
- Preserves all rights granted by LGPLv3, including library replacement/relinking and permitted reverse engineering for debugging modifications to LGPL libraries.
- Avoids conflicting no-modification/no-reverse-engineering terms for LGPL-covered components.

Recommend any required amendments before binary distribution.

## 5. Distribution and jurisdiction questions

Please advise on the exact markets and channels in which IUC is intended to be distributed, including Myanmar and any other intended territories. Determine whether local copyright, software distribution, consumer, contract, export or record-retention requirements add to the license obligations.

Confirm whether the chosen source archive delivery and written offer satisfy the selected LGPLv3 distribution route for the exact installer and portable package.

## 6. Reviewer outcome record

| Field | Reviewer to complete |
|---|---|
| Reviewer name / qualification / firm | Pending |
| Date and jurisdiction(s) reviewed | Pending |
| Exact IUC version / source commit | Pending |
| Installer and Qt source archive SHA-256 | Pending |
| Components and native files examined | Pending |
| GPL-only modules found / disposition | Pending |
| LGPL corresponding-source assessment | Pending |
| Replace/relink and installation-information assessment | Pending |
| Root Proprietary Application License assessment | Pending |
| Other third-party license issues | Pending |
| Required changes / limitations | Pending |
| Opinion / approval status | Pending |
| Signed report URL / retained record location | Pending |

**Do not set any IUC legal-approval GitHub variable to true unless the independent reviewer has approved the exact version-specific distribution package in a dated written record.**
