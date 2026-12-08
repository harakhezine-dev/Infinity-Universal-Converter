[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string[]]$ScanPath,
    [Parameter(Mandatory = $true)]
    [string]$ReportPath,
    [switch]$RequireAvailable
)
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$started = Get-Date
$normalized = @()
foreach ($entry in $ScanPath) {
    $resolved = (Resolve-Path -LiteralPath $entry).Path
    if (-not (Test-Path -LiteralPath $resolved)) {
        throw "Scan target does not exist: $entry"
    }
    $normalized += $resolved
}

function Write-ScanReport {
    param(
        [string]$Status,
        [string]$EngineVersion = "unknown",
        [string]$SignatureVersion = "unknown",
        [int]$SignatureAgeDays = -1,
        [object[]]$Detections = @(),
        [string]$FailureReason = ""
    )
    $report = [ordered]@{
        schema_version = 1
        scanner = "Microsoft Defender Antivirus"
        scan_status = $Status
        engine_version = $EngineVersion
        security_intelligence_version = $SignatureVersion
        signature_age_days = $SignatureAgeDays
        scan_started_utc = $started.ToUniversalTime().ToString("o")
        scan_completed_utc = (Get-Date).ToUniversalTime().ToString("o")
        targets = $normalized
        detections = $Detections
        failure_reason = $FailureReason
        limitations = @(
            "This hosted-runner malware scan does not constitute malware certification.",
            "It does not replace independent native-code security review or clean-client testing."
        )
    }
    $directory = Split-Path -Parent $ReportPath
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
    $report | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $ReportPath -Encoding UTF8
    if ($RequireAvailable -and $Status -ne "completed-no-new-detections") {
        throw "Microsoft Defender scan did not complete cleanly: $Status. $FailureReason"
    }
    Write-Host "Microsoft Defender scan status: $Status"
}

$commandsAvailable = (
    $null -ne (Get-Command Start-MpScan -ErrorAction SilentlyContinue) -and
    $null -ne (Get-Command Get-MpComputerStatus -ErrorAction SilentlyContinue) -and
    $null -ne (Get-Command Get-MpThreatDetection -ErrorAction SilentlyContinue) -and
    $null -ne (Get-Command Update-MpSignature -ErrorAction SilentlyContinue)
)
if (-not $commandsAvailable) {
    Write-ScanReport -Status "unavailable" -FailureReason "Microsoft Defender PowerShell commands are unavailable on this runner."
    return
}

try {
    $status = Get-MpComputerStatus
} catch {
    Write-ScanReport -Status "unavailable" -FailureReason "Microsoft Defender status query failed: $($_.Exception.Message)"
    return
}

if (-not $status.AMServiceEnabled -or -not $status.AntivirusEnabled -or -not $status.RealTimeProtectionEnabled) {
    Write-ScanReport -Status "unavailable" -EngineVersion $status.AMEngineVersion -SignatureVersion $status.AntivirusSignatureVersion -SignatureAgeDays $status.AntivirusSignatureAge -FailureReason "Microsoft Defender Antivirus or real-time protection is disabled."
    return
}

try {
    Update-MpSignature
    $status = Get-MpComputerStatus
} catch {
    Write-ScanReport -Status "failed" -EngineVersion $status.AMEngineVersion -SignatureVersion $status.AntivirusSignatureVersion -SignatureAgeDays $status.AntivirusSignatureAge -FailureReason "Microsoft Defender signature update failed: $($_.Exception.Message)"
    return
}

if (-not $status.AntivirusSignatureVersion -or $status.AntivirusSignatureAge -gt 7) {
    Write-ScanReport -Status "failed" -EngineVersion $status.AMEngineVersion -SignatureVersion $status.AntivirusSignatureVersion -SignatureAgeDays $status.AntivirusSignatureAge -FailureReason "Antivirus signatures are missing or older than seven days."
    return
}

try {
    foreach ($path in $normalized) {
        Start-MpScan -ScanType CustomScan -ScanPath $path
    }
    $detections = @(
        Get-MpThreatDetection |
        Where-Object {
            $_.InitialDetectionTime -and
            $_.InitialDetectionTime.ToUniversalTime() -ge $started.ToUniversalTime()
        }
    )
} catch {
    Write-ScanReport -Status "failed" -EngineVersion $status.AMEngineVersion -SignatureVersion $status.AntivirusSignatureVersion -SignatureAgeDays $status.AntivirusSignatureAge -FailureReason "Custom scan failed: $($_.Exception.Message)"
    return
}

if ($detections.Count -gt 0) {
    $summary = @(
        $detections | ForEach-Object {
            [ordered]@{
                threat_id = $_.ThreatID
                threat_name = $_.ThreatName
                resources = @($_.Resources)
                detection_time_utc = $_.InitialDetectionTime.ToUniversalTime().ToString("o")
            }
        }
    )
    Write-ScanReport -Status "detections-found" -EngineVersion $status.AMEngineVersion -SignatureVersion $status.AntivirusSignatureVersion -SignatureAgeDays $status.AntivirusSignatureAge -Detections $summary -FailureReason "One or more new detections were reported."
    throw "Microsoft Defender reported one or more detections in the IUC package."
}

Write-ScanReport -Status "completed-no-new-detections" -EngineVersion $status.AMEngineVersion -SignatureVersion $status.AntivirusSignatureVersion -SignatureAgeDays $status.AntivirusSignatureAge
