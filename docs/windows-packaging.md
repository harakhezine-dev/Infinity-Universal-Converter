# Windows packaging and deployment validation

## Scope

The Windows packaging workflow creates internal GitHub Actions artifacts for
Windows 10/11 x64 validation. It does not publish a GitHub Release, create a
version tag, or claim the application is production-ready.

The application is built on a Windows runner. PyInstaller is not a
cross-compiler; the Windows executable must be produced on Windows.

## Build outputs

A successful Windows packaging run provides:

- `IUC-Setup-3.0.0.exe` — per-user NSIS installer.
- `IUC-Portable-3.0.0.zip` — zipped PyInstaller one-folder directory.
- `IUC-Source-3.0.0.zip` — source snapshot for the exact workflow commit.
- `SHA256SUMS.txt` — SHA-256 checksums for the three files above.

The files are uploaded as a GitHub Actions artifact with a limited retention
period. No public Release or tag is created automatically.

## Runtime architecture

The build uses:

- Python 3.12 (the project runtime range).
- Setuptools 84.2.1 for the source build backend.
- PyInstaller 6.22.3 in one-folder mode.
- pip-audit 2.10.1 for the Python dependency vulnerability scan.
- The pinned PySide6-Essentials, Pillow, pypdf, cryptography, cffi, pycparser
  and pypdfium2 dependencies from `pyproject.toml`.
- NSIS 3.13 for the self-contained per-user installer.

One-folder packaging is selected so runtime DLLs, Qt plugins, PDFium,
resources and third-party notices can be inspected independently. The
PyInstaller specification explicitly collects Pillow's dynamic image
plugins and pypdfium2's PDFium runtime/bindings. PyInstaller's built-in Qt
hooks collect the required Qt modules and plugins.

## Windows version compatibility and lifecycle

The pinned Qt for Python 6.12.1 runtime supports Windows 10 version 1809 or
later (x64) and Windows 11 (x64). Qt 6.12 is the last Qt release line that
supports Windows 10; this is a technical compatibility statement, not an
extension of Microsoft's Windows 10 lifecycle.

Microsoft ended standard Windows 10 support on 2025-10-14. The Consumer
Extended Security Updates (ESU) period ended on 2026-10-13. The later ESU dates
(Year 2 through 2027-10-12 and Year 3 through 2028-10-10) apply to qualifying
Windows 10 Enterprise, Education and Pro editions in commercial use with the
appropriate ESU coverage; they do not extend ordinary consumer Windows 10
coverage. Devices without an applicable lifecycle or commercial ESU path no
longer receive regular Windows 10 security updates.

Windows 11 x64 is the recommended target for ordinary deployment. Windows 10
should only be used where the device remains covered by the applicable ESU
programme. The current GitHub Actions build uses Windows Server 2025 runners;
it does not constitute manual verification on Windows 10 or Windows 11 client
installations.

Sources:
- [Qt 6.12 Windows supported configurations](https://doc.qt.io/qt-6.12/windows.html)
- [Microsoft Windows 10 end of support](https://support.microsoft.com/en-us/windows/deployment/updates-lifecycle/windows-10-support-has-ended-on-october-14-2025)
- [Microsoft Extended Security Updates lifecycle](https://learn.microsoft.com/en-us/lifecycle/faq/extended-security-updates)
- [Qt's Windows 10 end-of-life guidance](https://www.qt.io/blog/windows-10-eol-plans-in-qt)

## Installer safety

The NSIS installer:

- Runs with user-level privileges only.
- Installs under `%LOCALAPPDATA%\Programs\IUC` by default.
- Creates Start Menu and Desktop shortcuts named `IUC`.
- Registers uninstall information under the current user's HKCU hive.
- Does not run commands, download dependencies or access the network at
  application launch.

The uninstaller removes the IUC installation directory, its own shortcuts,
and its own uninstall registry key. It does not delete
`%LOCALAPPDATA%\InfinityUniversalConverter`, converted files, user output
folders, old applications, or unrelated files.

## Automated validation

The workflow performs, in order:

1. Python source compilation and the full pytest suite on Windows.
2. Generation of a multi-resolution ICO from the repository's SVG.
3. Generation of the Windows version resource from `pyproject.toml`.
4. Collection of license files from the exact installed runtime wheels.
5. Export of the full installed build environment (including transitive,
   test and build tools), excluding the local editable IUC source.
6. Python package vulnerability audit and a build-environment CycloneDX SBOM
   from that exact installed-package snapshot.
7. Export of the exact eight pinned runtime distributions used by the frozen
   application, including Qt Essentials, pypdf, cryptography and their runtime
   support packages.
8. Python package vulnerability audit and a separate runtime-only CycloneDX
   SBOM from that exact eight-package snapshot.
9. PyInstaller one-folder build and inspection of its warning report.
10. NSIS installer build.
11. Install/uninstall smoke test in an isolated temporary directory.
12. Shortcut target checks and execution of `IUC.exe --smoke-test`.
13. PNG-to-JPEG, normal PDF-to-image ZIP and AES-256-encrypted PDF-to-image ZIP
    conversions from the frozen executable.
14. Verification that a sentinel file in the per-user application data
    directory survives installation and uninstallation.
15. Portable/source ZIP creation and SHA-256 checksum generation.

A failed frozen-app smoke test writes its Python traceback to
`%TEMP%\IUC-package-smoke-error.log`; the workflow uploads this file on
failure when it exists.

## Dependency SBOM scope

Two separate CycloneDX documents are uploaded:

- `build-environment-dependencies.cdx.json` represents the full installed
  build/test environment from a pinned `pip freeze --all` snapshot. It
  includes runtime, transitive, test and build packages; the local editable
  IUC source distribution itself is excluded.
- `runtime-dependencies.cdx.json` represents only the eight exact runtime
  distributions bundled for the application. Its matching
  `runtime-dependency-requirements.txt` is generated from the installed
  wheel metadata during packaging.

Both snapshots are audited against the current PyPI advisory database. The
runtime-only SBOM is the relevant Python package inventory for the frozen
application; the larger build-environment SBOM is retained for CI/toolchain
provenance. Neither report scans native Qt/PDFium DLLs or Windows OS binaries.

## License and redistribution gates

The packaging step copies license texts found in the exact Windows wheels
for PySide6-Essentials, shiboken6, Pillow, pypdf, cryptography, cffi,
pycparser and pypdfium2, and checks for the
pypdfium2 wheel's bundled PDFium license directory. The generated inventory
records the SPDX `License-Expression` from wheel metadata when available,
falling back to the legacy `License` field, and is included under
`_licenses`.

PySide6-Essentials 6.12.1 on PyPI is published with the license expression
`LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`. The PySide6 project states
that the PyPI wheel contents are valid for both its open-source and
commercial licensing paths. The bundled Essentials wheel also contains a
`LicenseRef-Qt-Commercial.txt` notice; that file is retained in the audit
but does not, by itself, describe every available licensing option or prove
that this application has satisfied the requirements of a selected option.
See the [PySide6-Essentials PyPI licensing statement](https://pypi.org/project/PySide6-Essentials/6.12.1/)
and [Qt licensing terms](https://doc.qt.io/qt-6/licensing.html).

For an open-source Qt path, LGPLv3/GPL requirements must be followed for the
specific Qt modules and the way the application is distributed. Some Qt
modules are GPL-only rather than LGPL. A commercial Qt license is another
available option. This project must record which path applies and complete
the associated compliance review before public binary distribution. This
documentation is not legal advice.

The application repository currently has no root source-code `LICENSE`
file. The project owner must choose and add an application source license
before granting public rights to use, modify or redistribute the project's
own source code. The packaging workflow does not invent that license.

## Remaining release checks

CI artifact creation is not a substitute for:

- Manual installation, launch, uninstall and upgrade testing on real
  Windows 10 (version 1809 or later) and Windows 11 x64 machines. Qt 6.12 is
  the last Qt release line that supports Windows 10.
- Verification with representative user documents and large files.
- Long-duration stress, memory and cancellation tests.
- Security review of native Windows DLLs and OS-level attack surfaces. The
  pip-audit report covers Python packages only.
- Review of all third-party notices and the application source license.
- A signed installer and executable for a trusted public distribution.
- Completion of layout-preserving DOCX/XLSX/PPTX conversion and
  Office-to-PDF workflows, plus English/Myanmar OCR and searchable-PDF.
  Current Office support is text-only extraction: DOCX/PPTX to TXT/Markdown
  and XLSX to CSV/TSV/Markdown or all-sheet CSV ZIP. It uses the Python
  standard library and does not render page/slide layouts or recalculate
  formulas. The separate text engine supports bounded TXT-to-Markdown,
  TXT-to-CSV, Markdown-to-TXT, CSV-to-TXT and CSV-to-Markdown operations.
  A privacy-aware SQLite job metadata store and History UI are integrated:
  browse, clear terminal records, change record-count retention, delete one
  terminal record and export metadata-only CSV. Age-based retention, filtering
  and broader export/recovery validation remain open.
- Windows handle-relative, no-replace output publication currently uses
  pinned native file/directory handles and `ntdll!NtSetInformationFile`
  with `FileRenameInformation` (information class 10). The Win32
  `SetFileInformationByHandle` wrapper returned `ERROR_INVALID_PARAMETER`
  when passed a non-NULL `RootDirectory` on the hosted Windows runner, so the
  implementation uses the native NT entry point rather than a path-based
  fallback. The latest verified Windows CI run passed the focused publication
  regression tests. Because this is an NT API dependency, test it on the
  supported Windows client matrix and retain fail-closed behavior if it fails.
  Independent security review is still required. Existing destination overwrite
  on Windows remains deliberately fail-closed.
- Completion of the staged requirements in
  [release-readiness.md](release-readiness.md), including bundled Office/OCR
  engine payloads and clean-machine offline validation.

Do not publish these artifacts as a production release until all applicable
gates have been closed and the application owner has approved the release.
