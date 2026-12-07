# PyInstaller one-folder bundle for Windows 10/11 x64.
# The build script creates build/windows/IUC.ico, version_info.txt and
# third_party_licenses/ before this spec is evaluated.

from pathlib import Path

from PyInstaller.utils.hooks import collect_all


ROOT = Path(SPECPATH).resolve().parents[1]
ICON = ROOT / "build" / "windows" / "IUC.ico"
VERSION_INFO = ROOT / "build" / "windows" / "version_info.txt"
SVG_ICON = ROOT / "app" / "assets" / "iuc.svg"
LICENSE_ROOT = ROOT / "build" / "windows" / "third_party_licenses"
OCR_RUNTIME = ROOT / "build" / "windows" / "ocr-runtime"
OCR_REFERENCE = ROOT / "build" / "windows" / "ocr-reference"
RUNTIME_FONTS = ROOT / "build" / "windows" / "runtime-fonts"

for required in (ICON, VERSION_INFO, SVG_ICON, LICENSE_ROOT, OCR_RUNTIME, OCR_REFERENCE, RUNTIME_FONTS):
    if not required.exists():
        raise FileNotFoundError(f"Missing Windows packaging input: {required}")

datas = [
    (str(OCR_RUNTIME), "ocr_runtime"),
    (str(OCR_REFERENCE), "ocr_reference"),
    (str(RUNTIME_FONTS), "fonts"),
    (str(SVG_ICON), "app/assets"),
]
binaries = []
hiddenimports = []

# PIL discovers format plugins dynamically. pypdfium2 loads its PDFium DLL
# and raw bindings at runtime, so collect both package trees explicitly.
for package_name in ("PIL", "pypdfium2", "pypdfium2_raw"):
    package_datas, package_binaries, package_hiddenimports = collect_all(package_name)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hiddenimports

for license_file in LICENSE_ROOT.rglob("*"):
    if license_file.is_file():
        relative_parent = license_file.parent.relative_to(LICENSE_ROOT)
        destination = Path("_licenses") / relative_parent
        datas.append((str(license_file), destination.as_posix()))

analysis = Analysis(
    [str(ROOT / "app" / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(analysis.pure)

exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="IUC",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON),
    version=str(VERSION_INFO),
)

collection = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="IUC",
)
