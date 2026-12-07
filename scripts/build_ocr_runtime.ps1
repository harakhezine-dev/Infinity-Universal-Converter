# Build a pinned offline Tesseract 5.5.5 x64 runtime for IUC.
# Network is used only during build; the installed application runs offline.
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BuildRoot = Join-Path $Root "build/windows"
$WorkRoot = Join-Path $BuildRoot "ocr-work"
$BundleRoot = Join-Path $BuildRoot "ocr-runtime"
$SourceRoot = Join-Path $WorkRoot "tesseract"
$VcpkgRoot = Join-Path $WorkRoot "vcpkg"
$DataRoot = Join-Path $WorkRoot "tessdata-fast"
$BestDataRoot = Join-Path $WorkRoot "tessdata-best"
$CMakeBuild = Join-Path $WorkRoot "tesseract-build"
$InstallRoot = Join-Path $WorkRoot "tesseract-install"
$VcpkgInstallRoot = Join-Path $VcpkgRoot "installed/x64-windows-static"

$TesseractTag = "5.5.5"
$TesseractCommit = "4292f6890aa86ef64eba32090358f40f69dd6d28"
$VcpkgCommit = "20653a81e106e32feb6db2eeb114e13926e1845f"
$TessdataFastCommit = "87416418657359cb625c412a48b6e1d6d41c29bd"
$TessdataBestCommit = "e12c65a915945e4c28e237a9b52bc4a8f39a0cec"
$ExpectedEngBlob = "bbef4675053b5b468cdb477053e28b1c698ba08e"
$ExpectedMyaBlob = "4adbb96ab500fb339f988de33eb8bb5717e8e6a6"
$ExpectedOsdBlob = "527457ca8f8fe1fda7c2f88bce3c0e4be12be9d0"

function Invoke-Native {
    param(
        [Parameter(Mandatory = $true)][string]$File,
        [Parameter(Mandatory = $true)][object[]]$Arguments
    )
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Native command failed ($LASTEXITCODE): $File $($Arguments -join ' ')"
    }
}

# Cleanup is restricted to two generated folders inside this repository.
$BuildPrefix = [IO.Path]::GetFullPath($BuildRoot) + [IO.Path]::DirectorySeparatorChar
foreach ($GeneratedPath in @($WorkRoot, $BundleRoot)) {
    $Full = [IO.Path]::GetFullPath($GeneratedPath)
    if (-not $Full.StartsWith($BuildPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to clean a path outside the IUC build directory: $Full"
    }
    if (Test-Path -LiteralPath $Full) {
        Remove-Item -LiteralPath $Full -Recurse -Force
    }
}
New-Item -ItemType Directory -Force -Path $WorkRoot, $BundleRoot | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $BundleRoot "tessdata") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $BundleRoot "licenses") | Out-Null

Write-Host "===== Fetch pinned Tesseract source ====="
Invoke-Native -File git -Arguments @(
    "clone", "--depth", "1", "--branch", $TesseractTag, "--single-branch",
    "https://github.com/tesseract-ocr/tesseract.git", $SourceRoot
)
$ActualTesseractCommit = (& git -C $SourceRoot rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $ActualTesseractCommit -ne $TesseractCommit) {
    throw "Tesseract source commit mismatch: $ActualTesseractCommit"
}

Write-Host "===== Fetch pinned vcpkg and Leptonica ====="
Invoke-Native -File git -Arguments @(
    "clone", "--filter=blob:none",
    "https://github.com/microsoft/vcpkg.git", $VcpkgRoot
)
Invoke-Native -File git -Arguments @("-C", $VcpkgRoot, "checkout", $VcpkgCommit)
$ActualVcpkgCommit = (& git -C $VcpkgRoot rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $ActualVcpkgCommit -ne $VcpkgCommit) {
    throw "vcpkg source commit mismatch: $ActualVcpkgCommit"
}
$Bootstrap = Join-Path $VcpkgRoot "bootstrap-vcpkg.bat"
Invoke-Native -File cmd.exe -Arguments @("/d", "/c", $Bootstrap, "-disableMetrics")
$VcpkgExe = Join-Path $VcpkgRoot "vcpkg.exe"
Invoke-Native -File $VcpkgExe -Arguments @(
    "install", "leptonica:x64-windows-static", "--disable-metrics"
)

Write-Host "===== Configure and build Tesseract x64 ====="
$Toolchain = Join-Path $VcpkgRoot "scripts/buildsystems/vcpkg.cmake"
$CMakeArgs = @(
    "-S", $SourceRoot,
    "-B", $CMakeBuild,
    "-G", "Visual Studio 17 2022",
    "-A", "x64",
    "-DCMAKE_TOOLCHAIN_FILE=$Toolchain",
    "-DVCPKG_TARGET_TRIPLET=x64-windows-static",
    "-DWIN32_MT_BUILD=ON",
    "-DCMAKE_INSTALL_PREFIX=$InstallRoot",
    "-DOPENMP_BUILD=OFF",
    "-DBUILD_TRAINING_TOOLS=OFF",
    "-DBUILD_TESTS=OFF",
    "-DGRAPHICS_DISABLED=ON",
    "-DDISABLED_LEGACY_ENGINE=ON",
    "-DDISABLE_ARCHIVE=ON",
    "-DDISABLE_CURL=ON"
)
Invoke-Native -File cmake -Arguments $CMakeArgs
Invoke-Native -File cmake -Arguments @(
    "--build", $CMakeBuild, "--config", "Release", "--target", "install", "--parallel", "2"
)

$TesseractExe = Join-Path $InstallRoot "bin/tesseract.exe"
if (-not (Test-Path -LiteralPath $TesseractExe -PathType Leaf)) {
    throw "The pinned Tesseract build did not produce bin/tesseract.exe"
}
Copy-Item -LiteralPath $TesseractExe -Destination $BundleRoot
$InstallBin = Join-Path $InstallRoot "bin"
if (Test-Path -LiteralPath $InstallBin -PathType Container) {
    Get-ChildItem -LiteralPath $InstallBin -File -Filter "*.dll" |
        Copy-Item -Destination $BundleRoot -Force
}

# Enforce the self-contained x64 runtime contract: a static vcpkg triplet and
# WIN32_MT_BUILD=ON must not leave MSVC CRT or Leptonica DLL dependencies.
$VsWhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio/Installer/vswhere.exe"
if (-not (Test-Path -LiteralPath $VsWhere -PathType Leaf)) {
    throw "Visual Studio vswhere.exe is required to verify native DLL dependencies"
}
$VsInstall = (& $VsWhere -latest -products "*" -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath).Trim()
if ($LASTEXITCODE -ne 0 -or -not $VsInstall) {
    throw "Could not locate the Visual Studio x64 C++ toolchain"
}
$MsvcRoot = Join-Path $VsInstall "VC/Tools/MSVC"
$MsvcVersions = Get-ChildItem -LiteralPath $MsvcRoot -Directory | Sort-Object Name -Descending
$Dumpbin = $null
foreach ($MsvcVersion in $MsvcVersions) {
    $Candidate = Join-Path $MsvcVersion.FullName "bin/Hostx64/x64/dumpbin.exe"
    if (Test-Path -LiteralPath $Candidate -PathType Leaf) {
        $Dumpbin = $Candidate
        break
    }
}
if (-not $Dumpbin) {
    throw "Could not locate dumpbin.exe for the Visual Studio x64 toolchain"
}
$NativeDependencies = (& $Dumpbin /DEPENDENTS $TesseractExe 2>&1 | Out-String)
if ($LASTEXITCODE -ne 0) {
    throw "Could not inspect Tesseract native dependencies: $NativeDependencies"
}
if ($NativeDependencies -match "(?im)^\s*(?:VCRUNTIME|MSVCP|CONCRT)[A-Z0-9_]*\.DLL\s*$") {
    throw "Tesseract still depends on a separately installed Microsoft Visual C++ runtime DLL"
}
if ($NativeDependencies -match "(?im)^\s*LEPTONICA[A-Z0-9_.-]*\.DLL\s*$") {
    throw "Tesseract still depends on a separate Leptonica DLL instead of the pinned static library"
}

Write-Host "===== Fetch pinned English fast and Myanmar best LSTM data ====="
foreach ($Repository in @(
    @{
        Path = $DataRoot
        Url = "https://github.com/tesseract-ocr/tessdata_fast.git"
        Commit = $TessdataFastCommit
        Files = @("eng.traineddata", "osd.traineddata", "LICENSE")
    },
    @{
        Path = $BestDataRoot
        Url = "https://github.com/tesseract-ocr/tessdata_best.git"
        Commit = $TessdataBestCommit
        Files = @("mya.traineddata", "LICENSE")
    }
)) {
    New-Item -ItemType Directory -Force -Path $Repository.Path | Out-Null
    Invoke-Native -File git -Arguments @("-C", $Repository.Path, "init")
    Invoke-Native -File git -Arguments @("-C", $Repository.Path, "remote", "add", "origin", $Repository.Url)
    Invoke-Native -File git -Arguments @(
        "-C", $Repository.Path, "fetch", "--depth", "1", "--filter=blob:none",
        "origin", $Repository.Commit
    )
    Invoke-Native -File git -Arguments @("-C", $Repository.Path, "sparse-checkout", "init", "--no-cone")
    $SparseCheckoutArguments = @(
        "-C", $Repository.Path, "sparse-checkout", "set", "--no-cone"
    ) + @($Repository.Files)
    Invoke-Native -File git -Arguments $SparseCheckoutArguments
    Invoke-Native -File git -Arguments @("-C", $Repository.Path, "checkout", "--detach", "FETCH_HEAD")
    $ActualCommit = (& git -C $Repository.Path rev-parse HEAD).Trim()
    if ($LASTEXITCODE -ne 0 -or $ActualCommit -ne $Repository.Commit) {
        throw "Traineddata source commit mismatch: $ActualCommit"
    }
}
$ActualEngBlob = (& git -C $DataRoot rev-parse "HEAD:eng.traineddata").Trim()
$ActualMyaBlob = (& git -C $BestDataRoot rev-parse "HEAD:mya.traineddata").Trim()
$ActualOsdBlob = (& git -C $DataRoot rev-parse "HEAD:osd.traineddata").Trim()
if ($LASTEXITCODE -ne 0 -or $ActualEngBlob -ne $ExpectedEngBlob) {
    throw "English fast traineddata Git blob SHA mismatch: $ActualEngBlob"
}
if ($LASTEXITCODE -ne 0 -or $ActualMyaBlob -ne $ExpectedMyaBlob) {
    throw "Myanmar best traineddata Git blob SHA mismatch: $ActualMyaBlob"
}
if ($LASTEXITCODE -ne 0 -or $ActualOsdBlob -ne $ExpectedOsdBlob) {
    throw "OSD auxiliary traineddata Git blob SHA mismatch: $ActualOsdBlob"
}
Copy-Item -LiteralPath (Join-Path $DataRoot "eng.traineddata") -Destination (Join-Path $BundleRoot "tessdata/eng.traineddata")
Copy-Item -LiteralPath (Join-Path $BestDataRoot "mya.traineddata") -Destination (Join-Path $BundleRoot "tessdata/mya.traineddata")
Copy-Item -LiteralPath (Join-Path $DataRoot "osd.traineddata") -Destination (Join-Path $BundleRoot "tessdata/osd.traineddata")

Write-Host "===== Bundle Tesseract OCR output configurations ====="
# Tesseract's searchable PDF renderer is a config file installed under
# share/tessdata/configs/pdf. Without this directory the "pdf" CLI config
# cannot be loaded by a relocated, offline runtime.
$InstalledTessdata = Join-Path $InstallRoot "share/tessdata"
$InstalledConfigs = Join-Path $InstalledTessdata "configs"
$InstalledTessConfigs = Join-Path $InstalledTessdata "tessconfigs"
$BundledConfigs = Join-Path $BundleRoot "tessdata/configs"
$BundledTessConfigs = Join-Path $BundleRoot "tessdata/tessconfigs"

foreach ($RequiredConfig in @("pdf", "txt")) {
    $ConfigPath = Join-Path $InstalledConfigs $RequiredConfig
    if (-not (Test-Path -LiteralPath $ConfigPath -PathType Leaf)) {
        throw "Required Tesseract output configuration is missing: $ConfigPath"
    }
}
if (-not (Test-Path -LiteralPath $InstalledTessdata -PathType Container)) {
    throw "Tesseract data installation directory is missing: $InstalledTessdata"
}
New-Item -ItemType Directory -Force -Path $BundledConfigs | Out-Null
Copy-Item -Path (Join-Path $InstalledConfigs "*") -Destination $BundledConfigs -Recurse -Force
if (-not (Test-Path -LiteralPath $InstalledTessConfigs -PathType Container)) {
    throw "Tesseract auxiliary configuration directory is missing: $InstalledTessConfigs"
}
New-Item -ItemType Directory -Force -Path $BundledTessConfigs | Out-Null
Copy-Item -Path (Join-Path $InstalledTessConfigs "*") -Destination $BundledTessConfigs -Recurse -Force
foreach ($RequiredConfig in @("pdf", "txt")) {
    if (-not (Test-Path -LiteralPath (Join-Path $BundledConfigs $RequiredConfig) -PathType Leaf)) {
        throw "Bundled Tesseract configuration is missing: $RequiredConfig"
    }
}

Write-Host "===== Collect redistribution notices ====="
Copy-Item -LiteralPath (Join-Path $SourceRoot "LICENSE") -Destination (Join-Path $BundleRoot "licenses/Tesseract-LICENSE.txt")
Copy-Item -LiteralPath (Join-Path $DataRoot "LICENSE") -Destination (Join-Path $BundleRoot "licenses/tessdata_fast-LICENSE.txt")
Copy-Item -LiteralPath (Join-Path $BestDataRoot "LICENSE") -Destination (Join-Path $BundleRoot "licenses/tessdata_best-LICENSE.txt")
$VcpkgShare = Join-Path $VcpkgInstallRoot "share"
$LicenseCount = 0
Get-ChildItem -LiteralPath $VcpkgShare -Directory | ForEach-Object {
    $Notice = Join-Path $_.FullName "copyright"
    if (Test-Path -LiteralPath $Notice -PathType Leaf) {
        $SafeName = ($_.Name -replace '[^A-Za-z0-9_.-]', '_')
        Copy-Item -LiteralPath $Notice -Destination (Join-Path $BundleRoot "licenses/vcpkg-$SafeName-copyright.txt")
        $LicenseCount++
    }
}
if ($LicenseCount -lt 2) {
    throw "Expected Leptonica and transitive vcpkg copyright notices; found $LicenseCount"
}
$VcpkgPackageList = & $VcpkgExe list
if ($LASTEXITCODE -ne 0) { throw "Could not obtain the vcpkg package inventory" }
$VcpkgPackageList | Set-Content -LiteralPath (Join-Path $BundleRoot "licenses/vcpkg-packages.txt") -Encoding utf8

Write-Host "===== Verify the bundled executable and language models ====="
$env:PATH = "$BundleRoot;$env:SystemRoot\System32"
$VersionOutput = & (Join-Path $BundleRoot "tesseract.exe") --version 2>&1 | Out-String
if ($LASTEXITCODE -ne 0 -or $VersionOutput -notmatch "tesseract 5\.5\.5") {
    throw "Bundled Tesseract version verification failed: $VersionOutput"
}
$LanguageOutput = & (Join-Path $BundleRoot "tesseract.exe") --list-langs --tessdata-dir (Join-Path $BundleRoot "tessdata") 2>&1 | Out-String
$LanguageCommandExitCode = $LASTEXITCODE
# Tesseract 5.5.x prints language identifiers indented or on the same line
# after the count header on some Windows builds. Match complete tokens rather
# than requiring each language to occupy an unindented line by itself.
$HasEnglishModel = $LanguageOutput -match "(?i)\beng\b"
$HasMyanmarModel = $LanguageOutput -match "(?i)\bmya\b"
$HasOsdModel = $LanguageOutput -match "(?i)\bosd\b"
if ($LanguageCommandExitCode -ne 0 -or -not $HasEnglishModel -or -not $HasMyanmarModel -or -not $HasOsdModel) {
    throw "Bundled OCR language-data verification failed (exit=$LanguageCommandExitCode, eng=$HasEnglishModel, mya=$HasMyanmarModel, osd=$HasOsdModel): $LanguageOutput"
}

Write-Host "===== Generate the complete runtime SHA-256 inventory ====="
$Files = [ordered]@{}
Get-ChildItem -LiteralPath $BundleRoot -File -Recurse |
    Sort-Object FullName |
    ForEach-Object {
        $Relative = $_.FullName.Substring($BundleRoot.Length).TrimStart('\').Replace('\', '/')
        $Hash = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        $Files[$Relative] = @{
            sha256 = $Hash
            size = [int64]$_.Length
        }
    }
foreach ($Required in @("tesseract.exe", "tessdata/eng.traineddata", "tessdata/mya.traineddata", "tessdata/osd.traineddata")) {
    if (-not $Files.Contains($Required)) {
        throw "OCR runtime inventory is missing a required file: $Required"
    }
}
$Manifest = @{
    runtime = "tesseract"
    version = $TesseractTag
    architecture = "x64"
    source = @{
        repository = "https://github.com/tesseract-ocr/tesseract"
        commit = $TesseractCommit
    }
    vcpkg = @{
        repository = "https://github.com/microsoft/vcpkg"
        commit = $VcpkgCommit
        triplet = "x64-windows-static"
        crt_linkage = "static"
        library_linkage = "static"
    }
    tessdata_fast = @{
        repository = "https://github.com/tesseract-ocr/tessdata_fast"
        commit = $TessdataFastCommit
        eng_blob = $ActualEngBlob
    }
    tessdata_best = @{
        repository = "https://github.com/tesseract-ocr/tessdata_best"
        commit = $TessdataBestCommit
        mya_blob = $ActualMyaBlob
    }
    model_variants = @{
        eng = "fast"
        mya = "best"
        osd = "fast"
    }
    languages = @("eng", "mya")
    auxiliary_languages = @("osd")
    files = $Files
}
$Manifest | ConvertTo-Json -Depth 12 |
    Set-Content -LiteralPath (Join-Path $BundleRoot "runtime-manifest.json") -Encoding utf8

Write-Host "OCR runtime built and verified:"
Write-Host "  Tesseract: $TesseractTag ($TesseractCommit)"
Write-Host "  English model: tessdata_fast ($TessdataFastCommit)"
Write-Host "  Myanmar model: tessdata_best ($TessdataBestCommit)"
Write-Host "  Languages: eng, mya"
Write-Host "  Runtime files: $($Files.Count)"
Write-Host "  License notices: $LicenseCount"
