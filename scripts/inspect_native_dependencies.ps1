[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateScript({ Test-Path -LiteralPath $_ -PathType Container })]
    [string]$RuntimeDirectory,
    [Parameter(Mandatory = $true)]
    [string]$ReportPath
)
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$programFilesX86 = [Environment]::GetEnvironmentVariable("ProgramFiles(x86)")
$vswhere = Join-Path $programFilesX86 "Microsoft Visual Studio/Installer/vswhere.exe"
if (-not (Test-Path -LiteralPath $vswhere -PathType Leaf)) { throw "Visual Studio vswhere.exe is required for native dependency analysis." }
$vsInstall = (& $vswhere -latest -products "*" -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath).Trim()
if ($LASTEXITCODE -ne 0 -or -not $vsInstall) { throw "Could not locate the Visual Studio x64 C++ toolchain." }
$dumpbin = $null
$msvcRoot = Join-Path $vsInstall "VC/Tools/MSVC"
foreach ($version in (Get-ChildItem -LiteralPath $msvcRoot -Directory | Sort-Object Name -Descending)) {
    $candidate = Join-Path $version.FullName "bin/Hostx64/x64/dumpbin.exe"
    if (Test-Path -LiteralPath $candidate -PathType Leaf) { $dumpbin = $candidate; break }
}
if (-not $dumpbin) { throw "dumpbin.exe was not found in the x64 Visual Studio toolchain." }

$root = (Resolve-Path -LiteralPath $RuntimeDirectory).Path
$files = @(Get-ChildItem -LiteralPath $root -File -Recurse | Where-Object {
    $_.Extension.ToLowerInvariant() -in @(".exe", ".dll", ".pyd")
})
if ($files.Count -eq 0) { throw "No native binaries were found for dependency analysis." }
$bundledNames = @{}
foreach ($file in $files) { $bundledNames[$file.Name.ToLowerInvariant()] = $true }

$systemDirectory = [Environment]::SystemDirectory
$systemNames = @(
    "advapi32.dll", "authz.dll", "bcrypt.dll", "bcryptprimitives.dll",
    "combase.dll", "comctl32.dll", "comdlg32.dll", "crypt32.dll",
    "d2d1.dll", "d3d11.dll", "d3d12.dll", "d3d9.dll", "dnsapi.dll",
    "dwrite.dll", "dwmapi.dll", "dxgi.dll", "gdi32.dll", "gdi32full.dll",
    "icuuc.dll", "imagehlp.dll", "imm32.dll", "iphlpapi.dll", "kernel32.dll",
    "kernelbase.dll", "mscms.dll", "mpr.dll", "msvcrt.dll", "ncrypt.dll",
    "netapi32.dll", "ntdll.dll", "ole32.dll", "oleaut32.dll", "propsys.dll",
    "psapi.dll", "rpcrt4.dll", "sechost.dll", "secur32.dll", "setupapi.dll",
    "shell32.dll", "shlwapi.dll", "uiautomationcore.dll", "user32.dll",
    "userenv.dll", "uxtheme.dll", "version.dll", "win32u.dll", "winhttp.dll",
    "winmm.dll", "ws2_32.dll", "wtsapi32.dll", "wintypes.dll"
)
$records = @()
foreach ($file in $files) {
    $output = & $dumpbin /DEPENDENTS $file.FullName 2>&1
    if ($LASTEXITCODE -ne 0) { throw "dumpbin dependency inspection failed for $($file.FullName)." }
    $lines = @($output | ForEach-Object { $_.ToString().Trim() })
    $dependencies = @($lines | Where-Object { $_ -match "^[A-Za-z0-9_.+-]+\.dll$" } | Sort-Object -Unique)
    $dependencyRecords = @()
    foreach ($dependency in $dependencies) {
        $lower = $dependency.ToLowerInvariant()
        $classification = if ($bundledNames.ContainsKey($lower)) {
            "bundled"
        } elseif ($lower.StartsWith("api-ms-win-") -or $lower.StartsWith("ext-ms-win-")) {
            "windows-system-dependency"
        } elseif (
            ($systemNames -contains $lower) -and
            (Test-Path -LiteralPath (Join-Path $systemDirectory $dependency) -PathType Leaf)
        ) {
            "windows-system-dependency"
        } else {
            "unresolved-review-required"
        }
        $dependencyRecords += [ordered]@{ name = $dependency; classification = $classification }
    }
    $records += [ordered]@{
        path = $file.FullName.Substring($root.Length).TrimStart("\")
        sha256 = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        dependencies = $dependencyRecords
    }
}

$unresolved = @($records | ForEach-Object { $_.dependencies } | Where-Object { $_.classification -eq "unresolved-review-required" })
$report = [ordered]@{
    schema_version = 1
    scanner = "Microsoft Visual Studio dumpbin /DEPENDENTS"
    runtime_root = $root
    native_file_count = $records.Count
    unresolved_dependency_count = $unresolved.Count
    native_dependency_review_status = if ($unresolved.Count -eq 0) { "no-unresolved-imports-detected" } else { "manual-review-required" }
    unresolved_dependencies_are_release_blockers = $true
    unresolved_imports = $unresolved
    files = $records
}
$directory = Split-Path -Parent $ReportPath
New-Item -ItemType Directory -Path $directory -Force | Out-Null
$report | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $ReportPath -Encoding UTF8
if ($unresolved.Count -gt 0) {
    $unresolved | Format-Table -AutoSize | Out-String | Write-Host
    Write-Warning "Unresolved native imports were recorded for manual review. This report is not a clean native dependency scan."
} else {
    Write-Host "No unresolved native DLL imports were detected across $($records.Count) binaries."
}
