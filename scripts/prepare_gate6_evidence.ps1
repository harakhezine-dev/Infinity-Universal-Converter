[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateScript({ Test-Path -LiteralPath $_ -PathType Leaf })]
    [string]$InstallerPath,

    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[0-9a-fA-F]{64}$')]
    [string]$ExpectedInstallerSha256,

    [Parameter(Mandatory = $true)]
    [ValidateScript({ Test-Path -LiteralPath $_ -PathType Container })]
    [string]$EvidenceDirectory,

    [string]$ExpectedSignerThumbprint,

    [string]$Windows10ServicingEvidenceUri
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Get-UninstallEntries {
    $paths = @(
        "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*"
    )
    foreach ($path in $paths) {
        if (Test-Path -Path $path) {
            Get-ItemProperty -Path $path -ErrorAction SilentlyContinue |
                Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_.DisplayName) }
        }
    }
}

if ($env:OS -ne "Windows_NT") {
    throw "Gate 6 preflight must run on a Windows client."
}

$os = Get-CimInstance -ClassName Win32_OperatingSystem
$computer = Get-CimInstance -ClassName Win32_ComputerSystem
$installer = (Resolve-Path -LiteralPath $InstallerPath).Path
$actualHash = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
$expectedHash = $ExpectedInstallerSha256.ToLowerInvariant()
$signature = Get-AuthenticodeSignature -LiteralPath $installer

$signingStatus = "unsigned"
$actualSignerThumbprint = ""
$timestampPresent = $false
if ($null -ne $signature.SignerCertificate) {
    $actualSignerThumbprint = ([string]$signature.SignerCertificate.Thumbprint -replace "\s", "").ToUpperInvariant()
}
if ($null -ne $signature.TimeStamperCertificate) {
    $timestampPresent = $true
}
if ($signature.Status -eq [System.Management.Automation.SignatureStatus]::Valid) {
    $signingStatus = "signed-and-verified"
} elseif ($signature.Status -eq [System.Management.Automation.SignatureStatus]::NotSigned) {
    $signingStatus = "unsigned"
}

$uninstallEntries = @(Get-UninstallEntries)
$commands = @("python", "python3", "py", "soffice", "libreoffice", "tesseract", "gs")
$commandFindings = @(
    foreach ($name in $commands) {
        $command = Get-Command $name -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -ne $command) {
            [pscustomobject]@{ Name = $name; Path = $command.Source }
        }
    }
)
$softwarePatterns = @(
    @{ Name = "Python"; Pattern = "(?i)^Python(\s|$)" },
    @{ Name = "Microsoft Office"; Pattern = "(?i)Microsoft (365|Office)" },
    @{ Name = "LibreOffice"; Pattern = "(?i)LibreOffice" },
    @{ Name = "Tesseract"; Pattern = "(?i)Tesseract" },
    @{ Name = "Ghostscript"; Pattern = "(?i)Ghostscript" },
    @{ Name = "Infinity Universal Converter"; Pattern = "(?i)Infinity Universal Converter|^IUC($|\s)" }
)
$installedSoftware = @(
    foreach ($pattern in $softwarePatterns) {
        foreach ($entry in $uninstallEntries) {
            if ([string]$entry.DisplayName -match $pattern.Pattern) {
                [pscustomobject]@{
                    Category = $pattern.Name
                    DisplayName = [string]$entry.DisplayName
                    DisplayVersion = [string]$entry.DisplayVersion
                }
            }
        }
    }
)

$physicalAdapters = @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue)
$activePhysicalAdapters = @($physicalAdapters | Where-Object { $_.Status -eq "Up" })
$defaultRoutes = @(
    Get-NetRoute -ErrorAction SilentlyContinue |
        Where-Object { $_.DestinationPrefix -in @("0.0.0.0/0", "::/0") }
)

$blockers = [System.Collections.Generic.List[string]]::new()
if ($actualHash -ne $expectedHash) {
    $blockers.Add("Installer SHA-256 does not match the expected candidate hash.")
}
if ($signature.Status -notin @(
    [System.Management.Automation.SignatureStatus]::Valid,
    [System.Management.Automation.SignatureStatus]::NotSigned
)) {
    $blockers.Add("Installer contains an invalid or untrusted Authenticode signature.")
}
if ($signingStatus -eq "signed-and-verified") {
    if (-not $timestampPresent) {
        $blockers.Add("Signed installer does not expose a trusted timestamp certificate.")
    }
    if (-not [string]::IsNullOrWhiteSpace($ExpectedSignerThumbprint)) {
        $expectedThumbprint = ($ExpectedSignerThumbprint -replace "\s", "").ToUpperInvariant()
        if ($actualSignerThumbprint -ne $expectedThumbprint) {
            $blockers.Add("Installer signer thumbprint does not match the expected publisher identity.")
        }
    }
}
if ($os.OSArchitecture -notmatch "64") {
    $blockers.Add("The test operating system is not x64.")
}
if ($activePhysicalAdapters.Count -gt 0 -or $defaultRoutes.Count -gt 0) {
    $blockers.Add("The machine is not demonstrably offline: disconnect physical adapters and remove default routes before first launch.")
}
if ($commandFindings.Count -gt 0) {
    $blockers.Add("One or more external converter/runtime commands are present.")
}
if ($installedSoftware.Count -gt 0) {
    $blockers.Add("One or more prohibited preinstalled applications or a prior IUC installation were detected.")
}
if ([string]$os.Caption -match "Windows 10" -and $Windows10ServicingEvidenceUri -notmatch "^https://") {
    $blockers.Add("Windows 10 requires a recorded, applicable security-servicing evidence URL.")
}
if ([string]$os.Caption -notmatch "Windows 10|Windows 11") {
    $blockers.Add("Only Windows 10/11 x64 client acceptance is in scope.")
}

$record = [ordered]@{
    schema_version = 1
    gate = "Gate 6"
    phase = "pre-install-preflight"
    captured_utc = [DateTime]::UtcNow.ToString("o")
    machine = @{
        os_caption = [string]$os.Caption
        os_version = [string]$os.Version
        os_build = [string]$os.BuildNumber
        os_architecture = [string]$os.OSArchitecture
        computer_manufacturer = [string]$computer.Manufacturer
        computer_model = [string]$computer.Model
    }
    installer = @{
        path = $installer
        expected_sha256 = $expectedHash
        actual_sha256 = $actualHash
        authenticode_status = [string]$signature.Status
        signing_status = $signingStatus
        signer_subject = if ($null -ne $signature.SignerCertificate) { $signature.SignerCertificate.Subject } else { $null }
        expected_signer_thumbprint = if ([string]::IsNullOrWhiteSpace($ExpectedSignerThumbprint)) { $null } else { $ExpectedSignerThumbprint }
        actual_signer_thumbprint = $actualSignerThumbprint
        timestamp_certificate_present = $timestampPresent
        unsigned_release_policy = "permitted-with-disclosure"
    }
    windows10_servicing_evidence_uri = $Windows10ServicingEvidenceUri
    network = @{
        active_physical_adapters = @($activePhysicalAdapters | ForEach-Object {
            @{ name = $_.Name; interface_description = $_.InterfaceDescription; status = [string]$_.Status }
        })
        default_route_count = $defaultRoutes.Count
    }
    detection_scope = "local-machine-prerequisite-inventory"
    external_commands = $commandFindings
    detected_software = $installedSoftware
    blockers = @($blockers)
    preflight_passed = ($blockers.Count -eq 0)
    acceptance_note = "Preflight only. This record does not prove installation, conversion, GUI, upgrade, repair, uninstall, or overall Gate 6 acceptance."
}

$stamp = [DateTime]::UtcNow.ToString("yyyyMMddTHHmmssZ")
$reportPath = Join-Path $EvidenceDirectory "IUC-Gate6-Preflight-$stamp.json"
$record | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $reportPath -Encoding UTF8
Write-Host "Gate 6 preflight evidence: $reportPath"

if ($blockers.Count -gt 0) {
    $blockers | ForEach-Object { Write-Error $_ }
    exit 2
}

Write-Host "Gate 6 preflight passed. Continue only with the documented manual acceptance protocol."
