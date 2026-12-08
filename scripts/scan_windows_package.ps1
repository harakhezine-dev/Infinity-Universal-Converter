[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string[]]$ScanPath,
    [Parameter(Mandatory = $true)]
    [string]$ReportPath,
    [switch]$RequireAvailable,
    [ValidateRange(1, 180)]
    [int]$TimeoutMinutes = 45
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
$eventLog = "Microsoft-Windows-Windows Defender/Operational"
$realTimeProtectionEnabled = $null

function Write-ScanReport {
    param(
        [string]$Status,
        [string]$EngineVersion = "unknown",
        [string]$SignatureVersion = "unknown",
        [int]$SignatureAgeDays = -1,
        [object[]]$Detections = @(),
        [object[]]$ScanEvents = @(),
        [string]$FailureReason = ""
    )
    $report = [ordered]@{
        schema_version = 1
        scanner = "Microsoft Defender Antivirus"
        scan_status = $Status
        engine_version = $EngineVersion
        security_intelligence_version = $SignatureVersion
        signature_age_days = $SignatureAgeDays
        real_time_protection_enabled = $realTimeProtectionEnabled
        scan_started_utc = $started.ToUniversalTime().ToString("o")
        scan_completed_utc = (Get-Date).ToUniversalTime().ToString("o")
        targets = $normalized
        scan_events = $ScanEvents
        detections = $Detections
        failure_reason = $FailureReason
        limitations = @(
            "A clean completed Defender custom scan is one malware-screening control, not malware certification.",
            "On-demand custom scan status is recorded separately from real-time protection state.",
            "It does not replace independent native-code security review or clean-client testing."
        )
    }
    $directory = Split-Path -Parent $ReportPath
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
    $report | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $ReportPath -Encoding UTF8
    if ($RequireAvailable -and $Status -ne "completed-no-new-detections") {
        throw "Microsoft Defender scan did not complete cleanly: $Status. $FailureReason"
    }
    Write-Host "Microsoft Defender scan status: $Status"
}

function Wait-ForDefenderScanCompletion {
    param(
        [string]$TargetPath,
        [datetime]$ScanRequestTime,
        [int]$Timeout
    )

    $deadline = (Get-Date).AddMinutes($Timeout)
    $scanId = $null
    $scanStartEvent = $null

    while ((Get-Date) -lt $deadline) {
        $startEvents = @(
            Get-WinEvent -FilterHashtable @{
                LogName = $eventLog
                Id = 1000
                StartTime = $ScanRequestTime.AddSeconds(-2)
            } -ErrorAction Stop |
            Sort-Object TimeCreated
        )

        foreach ($event in $startEvents) {
            $message = [string]$event.Message
            if ($message.IndexOf($TargetPath, [StringComparison]::OrdinalIgnoreCase) -lt 0) { continue }
            if ($message -notmatch "(?im)Scan ID:\s*(.+)$") { continue }
            $candidateId = $Matches[1].Trim().Trim("{}")
            if ([string]::IsNullOrWhiteSpace($candidateId)) { continue }
            if (-not $scanId) {
                $scanId = $candidateId
                $scanStartEvent = $event
            }
        }

        if ($scanId) {
            $finishEvents = @(
                Get-WinEvent -FilterHashtable @{
                    LogName = $eventLog
                    Id = 1001, 1002
                    StartTime = $scanStartEvent.TimeCreated
                } -ErrorAction Stop |
                Sort-Object TimeCreated
            )
            foreach ($event in $finishEvents) {
                $message = [string]$event.Message
                if ($message -notmatch [regex]::Escape($scanId)) { continue }
                if ($event.Id -eq 1002) {
                    throw "Microsoft Defender scan $scanId was cancelled or stopped before completion."
                }
                if ($event.Id -eq 1001) {
                    return [ordered]@{
                        scan_id = $scanId
                        start_event_id = $scanStartEvent.Id
                        completion_event_id = $event.Id
                        started_utc = $scanStartEvent.TimeCreated.ToUniversalTime().ToString("o")
                        completed_utc = $event.TimeCreated.ToUniversalTime().ToString("o")
                        target = $TargetPath
                        status = "completed"
                    }
                }
            }
        }
        Start-Sleep -Seconds 3
    }
    throw "Timed out waiting for Defender Event ID 1001 for custom scan target: $TargetPath"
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
    $null = Get-WinEvent -ListLog $eventLog -ErrorAction Stop
    $status = Get-MpComputerStatus
    $realTimeProtectionEnabled = [bool]$status.RealTimeProtectionEnabled
} catch {
    Write-ScanReport -Status "unavailable" -FailureReason "Defender status or Operational event log cannot be accessed: $($_.Exception.Message)"
    return
}

if (-not $status.AMServiceEnabled -or -not $status.AntivirusEnabled) {
    Write-ScanReport -Status "unavailable" -EngineVersion $status.AMEngineVersion -SignatureVersion $status.AntivirusSignatureVersion -SignatureAgeDays $status.AntivirusSignatureAge -FailureReason "Microsoft Defender Antivirus service or antivirus engine is disabled."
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

$completedScans = @()
try {
    foreach ($path in $normalized) {
        $scanRequestTime = Get-Date
        Start-MpScan -ScanType CustomScan -ScanPath $path
        $completedScans += Wait-ForDefenderScanCompletion -TargetPath $path -ScanRequestTime $scanRequestTime -Timeout $TimeoutMinutes
    }

    $detections = @(
        Get-MpThreatDetection |
        Where-Object {
            $_.InitialDetectionTime -and
            $_.InitialDetectionTime.ToUniversalTime() -ge $started.ToUniversalTime()
        }
    )
    $detectionEvents = @(
        Get-WinEvent -FilterHashtable @{
            LogName = $eventLog
            Id = 1006, 1116
            StartTime = $started
        } -ErrorAction Stop |
        ForEach-Object {
            [ordered]@{
                event_id = $_.Id
                event_record_id = $_.RecordId
                detection_time_utc = $_.TimeCreated.ToUniversalTime().ToString("o")
                message = [string]$_.Message
            }
        }
    )
} catch {
    Write-ScanReport -Status "failed" -EngineVersion $status.AMEngineVersion -SignatureVersion $status.AntivirusSignatureVersion -SignatureAgeDays $status.AntivirusSignatureAge -ScanEvents $completedScans -FailureReason "Defender scan lifecycle did not complete cleanly: $($_.Exception.Message)"
    return
}

if ($detections.Count -gt 0 -or $detectionEvents.Count -gt 0) {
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
    Write-ScanReport -Status "detections-found" -EngineVersion $status.AMEngineVersion -SignatureVersion $status.AntivirusSignatureVersion -SignatureAgeDays $status.AntivirusSignatureAge -Detections (@($summary) + @($detectionEvents)) -ScanEvents $completedScans -FailureReason "One or more new detections were reported."
    if ($detectionEvents.Count -gt 0) {
        Write-Host "Defender detection event evidence:"
        $detectionEvents | ConvertTo-Json -Depth 5 | Write-Host
    }
    throw "Microsoft Defender reported one or more detections in the IUC package."
}

Write-ScanReport -Status "completed-no-new-detections" -EngineVersion $status.AMEngineVersion -SignatureVersion $status.AntivirusSignatureVersion -SignatureAgeDays $status.AntivirusSignatureAge -ScanEvents $completedScans
