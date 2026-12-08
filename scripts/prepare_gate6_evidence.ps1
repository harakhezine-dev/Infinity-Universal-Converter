[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateScript({ Test-Path -LiteralPath $_ -PathType Leaf })]
    [string]$InstallerPath,

    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[0-9a-fA-F]{64}
    [ValidateScript({ Test-Path -LiteralPath $_ -PathType Container })]
    [string]$EvidenceDirectory,

    [string]$Windows10ServicingEvidenceUri
)

$ErrorActionPreference = "Stop"

function Get-UninstallEntries {
    $paths = @(
        "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*"
    )
    foreach ($path in $paths) {
        if (Test-Path $path) {
            Get-ItemProperty -Path $path -ErrorAction SilentlyContinue |
                Where-Object { -not [string]::IsNullOrWhiteSpace($_.DisplayName) }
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
$actualSignerThumbprint = ""
if ($null -ne $signature.SignerCertificate) {
    $actualSignerThumbprint = [string]$signature.SignerCertificate.Thumbprint
    $actualSignerThumbprint = $actualSignerThumbprint -replace "\s", ""
    $actualSignerThumbprint = $actualSignerThumbprint.ToUpperInvariant()
}
$expectedSignerThumbprint = [string]$ExpectedSignerThumbprint
$expectedSignerThumbprint = $expectedSignerThumbprint -replace "\s", ""
$expectedSignerThumbprint = $expectedSignerThumbprint.ToUpperInvariant()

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
    $blockers.Add("Installer SHA-256 does not match the approved value.")
}
if ($signature.Status -ne [System.Management.Automation.SignatureStatus]::Valid) {
    $blockers.Add("Installer Authenticode signature is not valid.")
}
if ($actualSignerThumbprint -ne $expectedSignerThumbprint) {
    $blockers.Add("Installer signer thumbprint does not match the approved publisher identity.")
}
if ($null -eq $signature.TimeStamperCertificate) {
    $blockers.Add("Installer does not expose a trusted timestamp certificate.")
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
        signer_subject = if ($null -ne $signature.SignerCertificate) { $signature.SignerCertificate.Subject } else { $null }
        expected_signer_thumbprint = $expectedSignerThumbprint
        actual_signer_thumbprint = $actualSignerThumbprint
        timestamp_certificate_present = ($null -ne $signature.TimeStamperCertificate)
    }
    windows10_servicing_evidence_uri = $Windows10ServicingEvidenceUri
    network = @{
        active_physical_adapters = @($activePhysicalAdapters | ForEach-Object {
            @{ name = $_.Name; interface_description = $_.InterfaceDescription; status = [string]$_.Status }
        })
        default_route_count = $defaultRoutes.Count
    }
    external_commands = $commandFindings
    detected_software = $installedSoftware
    blockers = @($blockers)
    preflight_passed = ($blockers.Count -eq 0)
    detection_scope = "PATH commands and uninstall registry entries only; portable binaries and unregistered installs require manual inspection."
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
)]
    [string]$ExpectedInstallerSha256,

    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[0-9a-fA-F ]{40,59}
    [ValidateScript({ Test-Path -LiteralPath $_ -PathType Container })]
    [string]$EvidenceDirectory,

    [string]$Windows10ServicingEvidenceUri
)

$ErrorActionPreference = "Stop"

function Get-UninstallEntries {
    $paths = @(
        "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*"
    )
    foreach ($path in $paths) {
        if (Test-Path $path) {
            Get-ItemProperty -Path $path -ErrorAction SilentlyContinue |
                Where-Object { -not [string]::IsNullOrWhiteSpace($_.DisplayName) }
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
    $blockers.Add("Installer SHA-256 does not match the approved value.")
}
if ($signature.Status -ne [System.Management.Automation.SignatureStatus]::Valid) {
    $blockers.Add("Installer Authenticode signature is not valid.")
}
if ($null -eq $signature.TimeStamperCertificate) {
    $blockers.Add("Installer does not expose a trusted timestamp certificate.")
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
        signer_subject = if ($null -ne $signature.SignerCertificate) { $signature.SignerCertificate.Subject } else { $null }
        timestamp_certificate_present = ($null -ne $signature.TimeStamperCertificate)
    }
    windows10_servicing_evidence_uri = $Windows10ServicingEvidenceUri
    network = @{
        active_physical_adapters = @($activePhysicalAdapters | ForEach-Object {
            @{ name = $_.Name; interface_description = $_.InterfaceDescription; status = [string]$_.Status }
        })
        default_route_count = $defaultRoutes.Count
    }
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
)]
    [string]$ExpectedSignerThumbprint,

    [Parameter(Mandatory = $true)]
    [ValidateScript({ Test-Path -LiteralPath $_ -PathType Container })]
    [string]$EvidenceDirectory,

    [string]$Windows10ServicingEvidenceUri
)

$ErrorActionPreference = "Stop"

function Get-UninstallEntries {
    $paths = @(
        "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*"
    )
    foreach ($path in $paths) {
        if (Test-Path $path) {
            Get-ItemProperty -Path $path -ErrorAction SilentlyContinue |
                Where-Object { -not [string]::IsNullOrWhiteSpace($_.DisplayName) }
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
    $blockers.Add("Installer SHA-256 does not match the approved value.")
}
if ($signature.Status -ne [System.Management.Automation.SignatureStatus]::Valid) {
    $blockers.Add("Installer Authenticode signature is not valid.")
}
if ($null -eq $signature.TimeStamperCertificate) {
    $blockers.Add("Installer does not expose a trusted timestamp certificate.")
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
        signer_subject = if ($null -ne $signature.SignerCertificate) { $signature.SignerCertificate.Subject } else { $null }
        timestamp_certificate_present = ($null -ne $signature.TimeStamperCertificate)
    }
    windows10_servicing_evidence_uri = $Windows10ServicingEvidenceUri
    network = @{
        active_physical_adapters = @($activePhysicalAdapters | ForEach-Object {
            @{ name = $_.Name; interface_description = $_.InterfaceDescription; status = [string]$_.Status }
        })
        default_route_count = $defaultRoutes.Count
    }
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
