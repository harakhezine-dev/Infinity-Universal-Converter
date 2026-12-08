[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string[]]$ScanPath,
    [Parameter(Mandatory = $true)]
    [string]$ReportPath
)
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ($null -eq (Get-Command Start-MpScan -ErrorAction SilentlyContinue) -or
    $null -eq (Get-Command Get-MpComputerStatus -ErrorAction SilentlyContinue) -or
    $null -eq (Get-Command Get-MpThreatDetection -ErrorAction SilentlyContinue)) {
    throw "Microsoft Defender Antivirus scanning commands are unavailable; refusing to mark the package scan as passed."
}
$status = Get-MpComputerStatus
if (-not $status.AMServiceEnabled -or -not $status.AntivirusEnabled -or -not $status.RealTimeProtectionEnabled) {
    throw "Microsoft Defender Antivirus or real-time protection is not enabled on this runner."
}
Update-MpSignature
$status = Get-MpComputerStatus
if (-not $status.AntivirusSignatureVersion -or $status.AntivirusSignatureAge -gt 7) {
    throw "Microsoft Defender signatures are missing or older than seven days."
}

$started = Get-Date
$normalized = @()
foreach ($entry in $ScanPath) {
    $resolved = (Resolve-Path -LiteralPath $entry).Path
    Start-MpScan -ScanType CustomScan -ScanPath $resolved
    $normalized += $resolved
}
$detections = @(
    Get-MpThreatDetection |
    Where-Object {
        $_.InitialDetectionTime -and $_.InitialDetectionTime.ToUniversalTime() -ge $started.ToUniversalTime()
    }
)
if ($detections.Count -gt 0) {
    $summary = $detections | ForEach-Object {
        [ordered]@{
            threat_id = $_.ThreatID
            threat_name = $_.ThreatName
            resources = @($_.Resources)
            detection_time_utc = $_.InitialDetectionTime.ToUniversalTime().ToString("o")
        }
    }
    $summary | ConvertTo-Json -Depth 6 | Write-Host
    throw "Microsoft Defender reported one or more detections in the IUC package."
}

$report = [ordered]@{
    schema_version = 1
    scanner = "Microsoft Defender Antivirus"
    scan_status = "completed-no-new-detections"
    engine_version = $status.AMEngineVersion
    security_intelligence_version = $status.AntivirusSignatureVersion
    signature_age_days = $status.AntivirusSignatureAge
    scan_started_utc = $started.ToUniversalTime().ToString("o")
    scan_completed_utc = (Get-Date).ToUniversalTime().ToString("o")
    targets = $normalized
    detections = @()
    limitations = @(
        "This hosted-runner malware scan does not constitute malware certification.",
        "It does not replace independent native-code security review or clean-client testing."
    )
}
$directory = Split-Path -Parent $ReportPath
New-Item -ItemType Directory -Path $directory -Force | Out-Null
$report | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $ReportPath -Encoding UTF8
Write-Host "Microsoft Defender package scan completed with no new detections."
