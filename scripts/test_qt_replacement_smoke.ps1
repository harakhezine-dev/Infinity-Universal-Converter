[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateScript({ Test-Path -LiteralPath $_ -PathType Container })]
    [string]$InstallDirectory,
    [string]$QtLibraryName = "Qt6Core.dll"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$root = (Resolve-Path -LiteralPath $InstallDirectory).Path
$exe = Join-Path $root "IUC.exe"
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "Installed IUC.exe was not found." }

$matches = @(Get-ChildItem -LiteralPath $root -Filter $QtLibraryName -File -Recurse)
if ($matches.Count -ne 1) { throw "Expected exactly one $QtLibraryName in the one-folder install; found $($matches.Count)." }
$target = $matches[0].FullName
$tempRoot = [Environment]::GetEnvironmentVariable("RUNNER_TEMP")
if ([string]::IsNullOrWhiteSpace($tempRoot)) { $tempRoot = [Environment]::GetEnvironmentVariable("TEMP") }
if ([string]::IsNullOrWhiteSpace($tempRoot)) { throw "No safe temporary directory is available for the Qt replacement test." }
$temp = Join-Path $tempRoot ("IUC-Qt-Replacement-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $temp -Force | Out-Null
$backup = Join-Path $temp $QtLibraryName
$marker = [Text.Encoding]::ASCII.GetBytes("IUC-LGPL-REPLACEMENT-SMOKE-" + [Guid]::NewGuid().ToString("N"))
$process = $null
$originalHash = $null
$replacementHash = $null
$restoreError = $null

function Wait-ForProcessExit {
    param([System.Diagnostics.Process]$Process, [int]$TimeoutSeconds = 30)

    if ($null -eq $Process) { return }
    try {
        if (-not $Process.HasExited) {
            Stop-Process -Id $Process.Id -Force -ErrorAction SilentlyContinue
        }
        if (-not $Process.WaitForExit($TimeoutSeconds * 1000)) {
            throw "IUC process $($Process.Id) did not exit within $TimeoutSeconds seconds."
        }
        $Process.Refresh()
        if (-not $Process.HasExited) {
            throw "IUC process $($Process.Id) still holds runtime files after termination."
        }
    }
    catch {
        if ($_.Exception.Message -like "IUC process*") { throw }
        # The process may already have exited between the state check and wait.
        try {
            $Process.Refresh()
            if (-not $Process.HasExited) { throw }
        }
        catch {
            throw "Could not confirm IUC process termination: $($_.Exception.Message)"
        }
    }
}

function Restore-OriginalQtLibrary {
    param(
        [string]$BackupPath,
        [string]$TargetPath,
        [int]$Attempts = 20
    )

    if (-not (Test-Path -LiteralPath $BackupPath -PathType Leaf)) {
        throw "The original Qt library backup is missing; refusing to continue."
    }
    $lastError = $null
    for ($attempt = 1; $attempt -le $Attempts; $attempt++) {
        try {
            # Prove that no process still has the target open with an exclusive
            # handle before replacing it. This avoids a race after Stop-Process.
            $probe = [IO.File]::Open(
                $TargetPath,
                [IO.FileMode]::Open,
                [IO.FileAccess]::ReadWrite,
                [IO.FileShare]::None
            )
            $probe.Dispose()
            Copy-Item -LiteralPath $BackupPath -Destination $TargetPath -Force
            return
        }
        catch {
            $lastError = $_
            Start-Sleep -Milliseconds ([Math]::Min(250 * $attempt, 2000))
        }
    }
    throw "Could not restore the original Qt library after $Attempts attempts: $($lastError.Exception.Message)"
}

try {
    $running = @(Get-Process -Name "IUC" -ErrorAction SilentlyContinue)
    if ($running.Count -gt 0) { throw "An IUC process is already running; stop it before testing library replacement." }

    $originalHash = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant()
    Copy-Item -LiteralPath $target -Destination $backup
    $stream = [IO.File]::Open($target, [IO.FileMode]::Append, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try {
        $stream.Write($marker, 0, $marker.Length)
        $stream.Flush($true)
    }
    finally {
        $stream.Dispose()
    }
    $replacementHash = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($replacementHash -eq $originalHash) { throw "Replacement test file hash did not change." }

    Write-Host "Launching IUC with modified $QtLibraryName (modified hash $replacementHash)..."
    $process = Start-Process -FilePath $exe -PassThru
    Start-Sleep -Seconds 12
    $process.Refresh()
    if ($process.HasExited) { throw "IUC exited after the modified Qt library was installed (exit $($process.ExitCode))." }

    $loadedModules = @($process.Modules | Where-Object { $_.ModuleName -ieq $QtLibraryName })
    if ($loadedModules.Count -ne 1) { throw "The modified Qt library was not visible in the running IUC process module list." }
    $loadedPath = [IO.Path]::GetFullPath($loadedModules[0].FileName)
    if (-not [string]::Equals($loadedPath, [IO.Path]::GetFullPath($target), [StringComparison]::OrdinalIgnoreCase)) {
        throw "IUC loaded a Qt library from an unexpected path: $loadedPath"
    }
    Write-Host "Modified Qt DLL was loaded successfully from the writable application directory."
}
finally {
    $processCleanupError = $null
    $restoreSucceeded = $false

    if ($null -ne $process) {
        try {
            Wait-ForProcessExit -Process $process -TimeoutSeconds 30
        }
        catch {
            $processCleanupError = $_.Exception.Message
        }
    }

    if ($null -ne $originalHash -and (Test-Path -LiteralPath $backup -PathType Leaf)) {
        try {
            Restore-OriginalQtLibrary -BackupPath $backup -TargetPath $target
            $restoreSucceeded = $true
        }
        catch {
            $restoreMessage = $_.Exception.Message
            # Preserve the backup directory for recovery if restoration fails.
            throw "Qt replacement cleanup failed. Process cleanup='$processCleanupError'; restore='$restoreMessage'; original backup retained at '$backup'."
        }
    }
    else {
        $restoreSucceeded = $true
    }

    if ($restoreSucceeded) {
        Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
    if (-not [string]::IsNullOrWhiteSpace($processCleanupError)) {
        throw "Qt replacement cleanup could not confirm process exit: $processCleanupError"
    }
}

if ($null -ne $originalHash -and
    (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant() -ne $originalHash) {
    throw "Original Qt library was not restored byte-for-byte after the replacement smoke test."
}
Write-Host "Qt replacement smoke test passed and original library hash was restored."

# This test changes a non-loaded PE overlay and verifies Windows loads the
# replacement DLL. It is not a Qt source rebuild or a full modified-ABI relink
# test; real Windows 10/11 client evidence is still required.
