# Qt / PySide6 LGPLv3 compliance record

Status: selected licensing route; technical validation and legal clearance are
still in progress. Do not use this document as a legal opinion.

## Selected licensing model

- Original Infinity Universal Converter application code: proprietary.
- PySide6-Essentials: 6.12.1, LGPLv3 option selected.
- Shiboken6: 6.12.1, LGPLv3 option selected.
- Qt shared libraries: 6.12.1, LGPLv3 only for exact modules whose applicable
  license permits LGPLv3 redistribution.
- Qt commercial license: not purchased or required for this selected route
  only if all LGPLv3 obligations are met.
- GPL-only Qt modules: not intentionally selected; any such binary in the
  final bundle is a release blocker unless separately resolved.

PySide6 and Shiboken package metadata lists alternative LGPL/GPL license
expressions. Selecting LGPLv3 is a project license choice for eligible
components; it does not change the license of a GPL-only module.

## Packaging design observations

The repository builds a PyInstaller one-folder distribution. The spec uses
the Analysis, EXE and COLLECT stages and does not intentionally statically
link Qt into the IUC application. Qt shared libraries and plugins are placed
as files in the frozen runtime.

The regular application startup path does not invoke the runtime SHA-256
manifest verifier. That verifier is used by packaging and installer tests;
it is not an application-startup anti-tamper gate. The normal per-user
installer does not install a kernel driver or apply machine-wide protection
to the installation directory.

These source-level observations support a replaceable shared-library design.
They do not prove that every Qt dependency in the final Windows bundle is
dynamically replaceable. A Windows client test must replace a compatible
LGPL Qt DLL, launch IUC, confirm that the replacement DLL was loaded, and
confirm that the application continues to operate. Record the Windows build,
original and replacement hashes, library identity, and result.

## Obligations to satisfy for each binary release

1. Include the complete LGPLv3 license text and a prominent Qt/PySide notice
   visible to the user and in the installer documentation.
2. Keep the proprietary application license separate and expressly preserve
   all rights granted by LGPLv3. Do not apply proprietary restrictions to
   LGPL-covered components.
3. Provide the complete corresponding source for the exact Qt, PySide and
   Shiboken libraries shipped, including applicable modifications and
   required build/install materials, or use a legally sufficient written offer.
4. Provide practical instructions for identifying, replacing and testing the
   shared Qt libraries in the one-folder application.
5. Do not add runtime integrity checks, installer protections or license
   terms that prevent replacement/relinking of LGPL libraries.
6. Preserve all upstream copyright notices and third-party license terms.
7. Keep the matching source bundle available for at least the period required
   by the selected LGPLv3 distribution method.
8. Obtain qualified review of the exact binaries, license choice, source
   correspondence, source offer, installer UX and applicable jurisdiction
   before public binary distribution.

## Pinned corresponding-source inputs

The Windows source-bundle builder uses the official Qt download servers and
checks size and SHA-256 before creating the separate source asset.

| Component | Version | Archive | Size (bytes) | SHA-256 |
|---|---:|---|---:|---|
| Qt framework | 6.12.1 | qt-everywhere-src-6.12.1.tar.xz | 444372928 | cedb7a6dd4aec5d1c9d03df46028a523c9a274869528a6f3041667f47d14966f |
| Qt for Python / PySide / Shiboken | 6.12.1 | pyside-setup-everywhere-src-6.12.1.tar.xz | 18260624 | 0aa1cc6fccad1a3d326c01a793597d2c7cc9c81a9da2c2dd37e5d0bab04f2300 |

The framework archive is approximately 424 MiB and the Qt for Python archive
approximately 17 MiB. They are kept as a separate source asset rather than
inflating the normal installer. The source-bundle build in CI is validation
evidence; a matching public release must publish the asset alongside the
binary distribution.

## Hosted Windows packaging evidence

Windows Packaging run #618 completed on Windows Server 2022 for Gate 4
commit `cf4ccec362c92b2e7e98f22920deda8e2d1586b5e02e8994f196d7ff91c280a3`.
It generated the pinned Qt/PySide/Shiboken corresponding-source archive,
license audit, Qt native runtime inventory, installer and runtime manifests.
The hosted install/launch/conversion/uninstall smoke test passed.

The source archive was generated and checksum-recorded, but was not yet
published as a durable release asset. The Qt runtime inventory is not a
complete license mapping and cannot establish that every included module
is eligible for LGPLv3 redistribution. Windows 10/11 client replacement and
independent legal review remain open.

## GPL-only module screening

The Qt 6.12 licensing reference identifies specific GPLv3-only modules for
open-source distributions. The Windows package inventory script screens the
conventional Qt shared-library names for the published GPL-only module set
and the packaging workflow fails closed when one of those names is detected.

This is an early guard only. A negative filename-denylist result is not proof
that the complete runtime has no GPL-only code or other separately licensed
components. The final reviewer must reconcile every native binary, plugin,
PySide extension and dependency against the exact release-specific Qt and
third-party license inventory. The generated audit therefore continues to
report license_mapping_verified=false and redistribution_cleared=false.

Qt 6.12 licensing reference:
https://doc.qt.io/qt-6.12/licensing.html

## Windows relinking acceptance procedure

1. Install the exact IUC build on a supported Windows client.
2. Back up the installed IUC directory.
3. Obtain the corresponding source bundle and build instructions.
4. Build a compatible LGPLv3 Qt shared library with matching architecture,
   ABI and compiler/runtime assumptions, or prepare a controlled modified
   build of the same library.
5. Replace only the corresponding Qt shared library in the one-folder
   runtime. Preserve required filenames and plugin structure.
6. Launch IUC and verify that the replacement library is loaded and the app
   remains functional. Record original/replacement SHA-256 hashes.
7. Confirm that app startup and installer/repair paths do not silently restore
   the original library or reject the replacement.
8. Do not change the proprietary IUC application code under this test;
   LGPL rights apply to the LGPL-covered libraries.

This is a test procedure, not a guarantee that arbitrary Qt versions or builds
are ABI-compatible.

## Open release blockers

- [ ] Exact Qt DLL, plugin, PySide extension and Shiboken binary inventory
      is generated from the final Windows bundle and mapped to component
      licenses.
- [ ] No GPL-only Qt module is present unless its use is separately resolved.
- [ ] Windows client modified-library replacement/relinking test passes.
- [ ] Corresponding source bundle is generated, verified and published with
      each matching official binary release.
- [ ] Qualified independent legal review approves the version-specific
      redistribution package.

Do not mark Gate 4 complete or create a public release while any blocker
above remains open.
