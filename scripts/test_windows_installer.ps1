[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateScript({ Test-Path -LiteralPath $_ -PathType Leaf })]
    [string]$InstallerPath
)

$ErrorActionPreference = "Stop"
$runnerTemp = $env:RUNNER_TEMP
if ([string]::IsNullOrWhiteSpace($runnerTemp)) {
    throw "RUNNER_TEMP is required for the isolated installer test."
}
if ($runnerTemp.Contains(" ")) {
    throw "RUNNER_TEMP contains spaces; NSIS /D paths must be passed without quotes."
}

$token = [Guid]::NewGuid().ToString("N")
$installDir = Join-Path $runnerTemp "IUC-Installer-Smoke-$token"
$dataDir = Join-Path $env:LOCALAPPDATA "InfinityUniversalConverter"
$marker = Join-Path $dataDir "installer-smoke-$token.keep"
$createdDataDir = -not (Test-Path -LiteralPath $dataDir -PathType Container)
$shortcuts = $null

function Assert-EqualPath([string]$Actual, [string]$Expected, [string]$Label) {
    $actualFull = [IO.Path]::GetFullPath($Actual).TrimEnd('\')
    $expectedFull = [IO.Path]::GetFullPath($Expected).TrimEnd('\')
    if (-not [string]::Equals($actualFull, $expectedFull, [StringComparison]::OrdinalIgnoreCase)) {
        throw "$Label target mismatch. Actual='$actualFull'; expected='$expectedFull'"
    }
}

try {
    New-Item -ItemType Directory -Path $dataDir -Force | Out-Null
    Set-Content -LiteralPath $marker -Value "preserve-me" -Encoding UTF8

    $installer = (Resolve-Path -LiteralPath $InstallerPath).Path
    Write-Host "Installing IUC from: $installer"
    $installProcess = Start-Process -FilePath $installer -ArgumentList @("/S", "/D=$installDir") -Wait -PassThru
    if ($installProcess.ExitCode -ne 0) {
        throw "NSIS installer exited with code $($installProcess.ExitCode)."
    }

    $exe = Join-Path $installDir "IUC.exe"
    $uninstaller = Join-Path $installDir "Uninstall.exe"
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
        throw "The installed IUC.exe is missing."
    }
    if (-not (Test-Path -LiteralPath $uninstaller -PathType Leaf)) {
        throw "The installed Uninstall.exe is missing."
    }

    $shortcuts = New-Object -ComObject WScript.Shell
    $desktop = $shortcuts.SpecialFolders("Desktop")
    $programs = $shortcuts.SpecialFolders("Programs")
    $desktopLink = Join-Path $desktop "IUC.lnk"
    $startMenuLink = Join-Path $programs "Infinity Universal Converter\IUC.lnk"

    foreach ($link in @($desktopLink, $startMenuLink)) {
        if (-not (Test-Path -LiteralPath $link -PathType Leaf)) {
            throw "Expected shortcut was not created: $link"
        }
        $shortcut = $shortcuts.CreateShortcut($link)
        Assert-EqualPath $shortcut.TargetPath $exe "Shortcut '$link'"
    }

    $env:QT_QPA_PLATFORM = "offscreen"
    $diagnostics = Join-Path $env:TEMP "IUC-package-smoke-error.log"
    Remove-Item -LiteralPath $diagnostics -Force -ErrorAction SilentlyContinue
    $ocrReport = Join-Path $runnerTemp "IUC-OCR-reference-report.json"
    Remove-Item -LiteralPath $ocrReport -Force -ErrorAction SilentlyContinue
    $env:IUC_OCR_REPORT = $ocrReport
    Write-Host "Running frozen application Qt/image/PDFium/OCR smoke test..."
    $smokeProcess = Start-Process -FilePath $exe -ArgumentList @("--smoke-test") -Wait -PassThru
    if ($smokeProcess.ExitCode -ne 0) {
        if (Test-Path -LiteralPath $diagnostics -PathType Leaf) {
            Get-Content -LiteralPath $diagnostics | Write-Host
        }
        throw "Frozen application smoke test failed with exit code $($smokeProcess.ExitCode)."
    }

    Write-Host "Uninstalling IUC silently..."
    $uninstallProcess = Start-Process -FilePath $uninstaller -ArgumentList @("/S") -Wait -PassThru
    if ($uninstallProcess.ExitCode -ne 0) {
        throw "NSIS uninstaller exited with code $($uninstallProcess.ExitCode)."
    }

    if (Test-Path -LiteralPath $installDir) {
        throw "The IUC installation directory remains after uninstall."
    }
    foreach ($link in @($desktopLink, $startMenuLink)) {
        if (Test-Path -LiteralPath $link) {
            throw "The IUC shortcut remains after uninstall: $link"
        }
    }
    if (-not (Test-Path -LiteralPath $marker -PathType Leaf)) {
        throw "The installer or uninstaller deleted IUC user data."
    }

    Write-Host "Installer smoke test passed: install, shortcuts, packaged runtime, uninstall, and user-data preservation."
}
finally {
    if (Test-Path -LiteralPath $marker) {
        Remove-Item -LiteralPath $marker -Force
    }
    if ($createdDataDir -and (Test-Path -LiteralPath $dataDir -PathType Container)) {
        $remaining = Get-ChildItem -LiteralPath $dataDir -Force
        if ($remaining.Count -eq 0) {
            Remove-Item -LiteralPath $dataDir -Force
        }
    }
    if (Test-Path -LiteralPath $installDir) {
        Remove-Item -LiteralPath $installDir -Recurse -Force
    }
    if ($null -ne $shortcuts) {
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($shortcuts)
    }
}
