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
$offlineFirewallRules = @()
$originalPath = [Environment]::GetEnvironmentVariable('PATH', 'Process')
$originalEmptyPathFlag = [Environment]::GetEnvironmentVariable('IUC_EXPECT_EMPTY_PATH', 'Process')
$originalEmptyPathVerifiedFlag = [Environment]::GetEnvironmentVariable('IUC_EMPTY_PATH_VERIFIED', 'Process')
$originalNetworkIsolation = [Environment]::GetEnvironmentVariable('IUC_NETWORK_ISOLATION', 'Process')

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

    # Validate every installed application file against the build-time SHA-256
    # manifest. This runs on the build runner; the installed app needs no Python.
    $manifestScript = Join-Path (Split-Path -Parent $PSScriptRoot) "scripts/runtime_manifest.py"
    python $manifestScript --verify --root $installDir
    if ($LASTEXITCODE -ne 0) { throw "Installed runtime file integrity verification failed." }

    $tesseractFiles = @(Get-ChildItem -LiteralPath $installDir -Filter "tesseract.exe" -File -Recurse)
    if ($tesseractFiles.Count -ne 1) {
        throw "Expected exactly one bundled Tesseract executable; found $($tesseractFiles.Count)."
    }

    # Require active Windows Firewall profiles and create process-scoped outbound
    # BLOCK rules for the application and its only external converter process.
    $firewallProfiles = @(Get-NetFirewallProfile -Profile Domain,Private,Public)
    if ($firewallProfiles.Count -ne 3 -or @($firewallProfiles | Where-Object { -not $_.Enabled }).Count -gt 0) {
        throw "Windows Firewall must be enabled for all profiles to validate offline execution."
    }
    $programsToBlock = @($exe, $tesseractFiles[0].FullName)
    for ($index = 0; $index -lt $programsToBlock.Count; $index++) {
        $program = [IO.Path]::GetFullPath($programsToBlock[$index])
        $ruleName = "IUCOfflineSmoke-$token-$index"
        New-NetFirewallRule -Name $ruleName -DisplayName $ruleName -Direction Outbound -Program $program -Action Block -Profile Any -Enabled True -Protocol Any | Out-Null
        $offlineFirewallRules += $ruleName
        $rule = Get-NetFirewallRule -Name $ruleName -ErrorAction Stop
        $applicationFilter = Get-NetFirewallApplicationFilter -AssociatedNetFirewallRule $rule
        if ($rule.Enabled -ne "True" -or $rule.Direction -ne "Outbound" -or $rule.Action -ne "Block") {
            throw "Offline firewall rule is not active: $ruleName"
        }
        if ([IO.Path]::GetFullPath($applicationFilter.Program) -ne $program) {
            throw "Offline firewall rule does not target the expected executable: $program"
        }
    }

    $env:QT_QPA_PLATFORM = "offscreen"
    $diagnostics = Join-Path $env:TEMP "IUC-package-smoke-error.log"
    Remove-Item -LiteralPath $diagnostics -Force -ErrorAction SilentlyContinue
    $ocrReport = Join-Path $runnerTemp "IUC-OCR-reference-report.json"
    Remove-Item -LiteralPath $ocrReport -Force -ErrorAction SilentlyContinue
    $env:IUC_OCR_REPORT = $ocrReport
    $env:IUC_EXPECT_EMPTY_PATH = "1"
    $env:IUC_EMPTY_PATH_VERIFIED = "1"
    $env:IUC_NETWORK_ISOLATION = "windows-firewall-outbound-block"
    $env:PATH = ""
    if ($env:PATH -ne "") { throw "The frozen application PATH was not emptied." }
    Write-Host "Running frozen application with empty PATH and verified outbound firewall blocks..."
    $smokeProcess = Start-Process -FilePath $exe -ArgumentList @("--smoke-test") -Wait -PassThru
    if ($smokeProcess.ExitCode -ne 0) {
        if (Test-Path -LiteralPath $diagnostics -PathType Leaf) {
            Get-Content -LiteralPath $diagnostics | Write-Host
        }
        throw "Frozen application isolated smoke test failed with exit code $($smokeProcess.ExitCode)."
    }
    [Environment]::SetEnvironmentVariable("PATH", $originalPath, "Process")
    Write-Host "Testing writable Qt shared-library replacement and restoration..."
    & (Join-Path $PSScriptRoot "test_qt_replacement_smoke.ps1") -InstallDirectory $installDir -QtLibraryName "Qt6Core.dll"
    if ($LASTEXITCODE -ne 0) { throw "Qt shared-library replacement smoke test failed." }
    python $manifestScript --verify --root $installDir
    if ($LASTEXITCODE -ne 0) { throw "Installed runtime integrity verification failed after Qt library restoration." }
    [Environment]::SetEnvironmentVariable("IUC_EXPECT_EMPTY_PATH", $originalEmptyPathFlag, "Process")
    [Environment]::SetEnvironmentVariable("IUC_EMPTY_PATH_VERIFIED", $originalEmptyPathVerifiedFlag, "Process")
    [Environment]::SetEnvironmentVariable("IUC_NETWORK_ISOLATION", $originalNetworkIsolation, "Process")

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
    foreach ($ruleName in $offlineFirewallRules) {
        Remove-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue
    }
    [Environment]::SetEnvironmentVariable("PATH", $originalPath, "Process")
    [Environment]::SetEnvironmentVariable("IUC_EXPECT_EMPTY_PATH", $originalEmptyPathFlag, "Process")
    [Environment]::SetEnvironmentVariable("IUC_EMPTY_PATH_VERIFIED", $originalEmptyPathVerifiedFlag, "Process")
    [Environment]::SetEnvironmentVariable("IUC_NETWORK_ISOLATION", $originalNetworkIsolation, "Process")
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
