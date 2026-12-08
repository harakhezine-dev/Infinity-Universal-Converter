# Qt LGPLv3 replacement and relinking acceptance — Windows 10/11

**Purpose:** collect client-device evidence that recipients can replace an LGPL-covered Qt shared library in the installed IUC application and run the resulting application.

**Status:** procedure only. A test is not passed until the evidence fields below are completed for both Windows 10 and Windows 11.

## 1. Separate the three test levels

1. Hosted replacement smoke: the Windows Server 2022 packaging workflow modifies the installed Qt6Core.dll PE overlay, starts IUC, verifies the module path, restores the original bytes and verifies the runtime manifest. It checks that the application loads a byte-different library at the expected writable path. It does **not** prove ABI-compatible relinking or a working modified Qt build.
2. Client modified-library replacement: replace a Qt library with a compatible modified build on a real Windows 10 or Windows 11 client, confirm the modified library is loaded, and verify the application still functions.
3. Corresponding-source build/relink: use the matching Qt 6.12.1 and Qt for Python/PySide/Shiboken 6.12.1 corresponding source, build a compatible shared Qt library, replace the shipped library and run the application. This is the strongest practical evidence for the LGPL shared-library replacement path.

Do not mark Gate 4 relinking acceptance complete from level 1 alone.

## 2. Required inputs

- The exact IUC Windows x64 installer and portable bundle being reviewed.
- The matching IUC-Qt-LGPLv3-Corresponding-Sources-6.12.1.zip asset from the same build/release.
- Its SOURCE-MANIFEST.json, README and SHA-256 checksum file.
- The exact qt-runtime-inventory.json, iuc-runtime-manifest.json, native SBOM and third-party notices from the same source commit.
- A compatible modified Qt shared-library build with its own source/build record.
- A clean test device or VM snapshot; do not use a primary production installation.
- Administrator access only if the selected device's policy requires it. IUC itself should remain a per-user installation.

## 3. Verify source bundle and baseline package

On the Windows test device, open PowerShell:

~~~powershell
$QtSourceZip = "C:\IUC-Evidence\IUC-Qt-LGPLv3-Corresponding-Sources-6.12.1.zip"
$ExpectedBundleHash = "<paste the published SHA-256 value>"
$ActualBundleHash = (Get-FileHash -LiteralPath $QtSourceZip -Algorithm SHA256).Hash.ToLowerInvariant()
if ($ActualBundleHash -ne $ExpectedBundleHash.ToLowerInvariant()) {
    throw "Qt corresponding-source bundle checksum mismatch."
}

$Installer = "C:\IUC-Evidence\IUC-Setup-3.0.0.exe"
Get-FileHash -LiteralPath $Installer -Algorithm SHA256
Get-AuthenticodeSignature -LiteralPath $Installer | Format-List Status,StatusMessage,SignerCertificate
~~~

Confirm that the source asset, installer and release manifest identify the same IUC version and source commit. Record the installer SHA-256, Qt source ZIP SHA-256 and original Qt DLL SHA-256 before making changes.

## 4. Baseline install and capture the actual Qt load path

1. Install the exact per-user installer into the default IUC directory.
2. Start IUC normally and verify that its main workspace opens.
3. Start at least one basic supported conversion and save the result to a test folder.
4. Inspect loaded modules while IUC is running. PowerShell can list module names and paths:

~~~powershell
$process = Get-Process -Name "IUC" -ErrorAction Stop
$process.Modules |
    Where-Object { $_.ModuleName -match "^Qt6.*\.dll$" } |
    Select-Object ModuleName,FileName |
    Sort-Object ModuleName
~~~

Record the full path for every Qt DLL being tested. Use the exact path identified by the process; do not assume all PyInstaller layouts put Qt DLLs in the same directory.

## 5. Build a compatible modified Qt library

Use the matching corresponding source and build environment. The modified library must be compatible with the shipped runtime:

- Same Qt major/minor/patch release unless the test plan explicitly documents and validates another ABI-compatible version.
- Same CPU architecture (Windows x64).
- Compatible MSVC toolset and Microsoft C/C++ runtime assumptions.
- Matching Qt configuration and required build options for the shipped PySide/Shiboken bindings.
- Required Qt dependencies and plugins retained in a consistent layout.

Create a controlled source change that provides a harmless, verifiable marker in the modified Qt build while preserving the exported ABI used by IUC. Record the exact source diff, build command, toolchain versions, output DLL SHA-256 and exported-symbol comparison. Do not change the proprietary IUC application code.

A random DLL, an unrelated Qt DLL, a corrupt file, a renamed library or an appended PE overlay is not an ABI-compatible modified Qt build and cannot satisfy this test.

## 6. Replace one library and verify loaded modified bytes

1. Close all IUC processes.
2. Back up the original DLL outside the IUC installation directory.
3. Record its SHA-256 and file version.
4. Copy the compatible modified DLL to the exact loaded-module path from section 4, retaining the required filename.
5. Record the replacement DLL SHA-256 and verify it differs from the original.
6. Start IUC. Confirm the running process reports the expected DLL path from the IUC installation directory.
7. Verify the marker from the modified build is present in the on-disk DLL that was loaded. Compare the module path, file hash and build record.
8. Verify no startup integrity check or installer action rejects the compatible modified LGPL DLL.

If Windows reports that the file is in use, close the process and retry. Do not force-delete a loaded DLL or modify unrelated application files.

## 7. Functional regression after replacement

While the modified DLL is loaded, verify and record:

- IUC starts without a Qt platform-plugin error.
- Main window, menus, tabs, settings, dialogs and accessibility/keyboard navigation still work.
- At least one image conversion succeeds and its output opens.
- At least one PDF workflow succeeds if PDFium/PDF features are part of the tested release.
- At least one Office workflow succeeds if included in the tested release.
- OCR UI opens and a small synthetic English/Myanmar reference case behaves as expected if OCR is included in the tested release.
- The application closes normally and does not leave an orphaned process.

Do not label an unsupported conversion as tested. Attach only synthetic or non-sensitive test documents.

## 8. Installer, update and restore tests

- Re-run the installer or the documented upgrade procedure and observe whether it overwrites the modified LGPL library. Record the behaviour. An installer must not use a proprietary anti-tamper check to prevent recipients from exercising LGPL rights.
- Do not assume the product has a repair mode if no repair function exists. Test only actual installer/update operations present in the submitted build.
- Restore the original DLL after the test or restore the VM snapshot.
- Verify the original DLL SHA-256 matches the baseline.
- Verify the IUC runtime manifest after restoration.
- Run IUC once more with the restored original library.

The test environment should be returned to its initial state. Retain the modified DLL and source only in the controlled evidence archive, not in the official release assets.

## 9. Required evidence record

| Field | Windows 10 | Windows 11 |
|---|---|---|
| Edition / build / architecture | Pending | Pending |
| Device or VM identifier (non-sensitive) | Pending | Pending |
| IUC version and source commit | Pending | Pending |
| Installer SHA-256 | Pending | Pending |
| Qt source ZIP SHA-256 | Pending | Pending |
| Original Qt DLL path / version / SHA-256 | Pending | Pending |
| Modified Qt build source diff / toolchain | Pending | Pending |
| Modified Qt DLL SHA-256 | Pending | Pending |
| Confirmed loaded module path / marker | Pending | Pending |
| IUC UI and conversion regression | Pending | Pending |
| Installer/update replacement behaviour | Pending | Pending |
| Original DLL restored and hash verified | Pending | Pending |
| Tester / date / evidence archive URL | Pending | Pending |
| Result / defects / reviewer sign-off | Pending | Pending |

**Acceptance:** a compatible modified Qt build is loaded from the installed application directory, the application continues to function on both Windows 10 and Windows 11, the update/installer path does not block LGPL replacement rights, and original files are restored after the test. Independent review must still confirm that the tested libraries correspond to the exact shipped Qt components and licensing option.
