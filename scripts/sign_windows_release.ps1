[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateScript({ Test-Path -LiteralPath $_ -PathType Container })]
    [string]$RuntimeDirectory,
    [string]$InstallerPath,
    [switch]$InstallerOnly,
    [Parameter(Mandatory = $true)]
    [string]$AttestationPath
)
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$required = @("IUC_SIGNING_CERT_PFX_BASE64", "IUC_SIGNING_CERT_PASSWORD", "IUC_SIGNING_CERT_THUMBPRINT", "IUC_TIMESTAMP_SERVER")
foreach ($name in $required) {
    if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($name))) {
        throw "Required signing secret is not configured: $name"
    }
}
$expectedThumbprint = $env:IUC_SIGNING_CERT_THUMBPRINT -replace "\s", ""
if ($expectedThumbprint -notmatch "^[0-9A-Fa-f]{40}$") { throw "IUC_SIGNING_CERT_THUMBPRINT must be a 40-character SHA-1 thumbprint." }
if ($env:IUC_TIMESTAMP_SERVER -notmatch "^https://") { throw "IUC_TIMESTAMP_SERVER must use HTTPS." }

$root = (Resolve-Path -LiteralPath $RuntimeDirectory).Path
$tempRoot = [Environment]::GetEnvironmentVariable("RUNNER_TEMP")
if ([string]::IsNullOrWhiteSpace($tempRoot)) { $tempRoot = [Environment]::GetEnvironmentVariable("TEMP") }
$temp = Join-Path $tempRoot ("IUC-Signing-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $temp -Force | Out-Null
$pfxPath = Join-Path $temp "signing.pfx"
$storePath = "Cert:\CurrentUser\My\$expectedThumbprint"
$imported = $false
$password = $null
$previewCert = $null
if (Test-Path -LiteralPath $storePath) {
    throw "The configured signing certificate is already present in the runner certificate store. Use a clean ephemeral runner/store; refusing to risk removing a pre-existing identity."
}

function Get-SignTool {
    $programFilesX86 = [Environment]::GetEnvironmentVariable("ProgramFiles(x86)")
    $kitsRoot = Join-Path $programFilesX86 "Windows Kits/10/bin"
    $candidates = @(
        Get-ChildItem -LiteralPath $kitsRoot -Filter signtool.exe -File -Recurse -ErrorAction Stop |
        Where-Object { $_.Directory.Name -eq "x64" } |
        Sort-Object { [version]$_.Directory.Parent.Name } -Descending
    )
    if ($candidates.Count -eq 0) { throw "Windows SDK x64 signtool.exe was not found." }
    return $candidates[0].FullName
}

try {
    $pfxBytes = [Convert]::FromBase64String($env:IUC_SIGNING_CERT_PFX_BASE64)
    if ($pfxBytes.Length -gt 10MB -or $pfxBytes.Length -lt 512) { throw "Signing certificate payload has an invalid size." }
    [IO.File]::WriteAllBytes($pfxPath, $pfxBytes)
    [Array]::Clear($pfxBytes, 0, $pfxBytes.Length)

    $password = ConvertTo-SecureString $env:IUC_SIGNING_CERT_PASSWORD -AsPlainText -Force
    $previewCert = [System.Security.Cryptography.X509Certificates.X509Certificate2]::new(
        $pfxPath,
        $env:IUC_SIGNING_CERT_PASSWORD,
        [System.Security.Cryptography.X509Certificates.X509KeyStorageFlags]::EphemeralKeySet
    )
    if ($previewCert.Thumbprint -ne $expectedThumbprint) {
        throw "The PFX certificate identity does not match the configured thumbprint."
    }
    $cert = Import-PfxCertificate -FilePath $pfxPath -CertStoreLocation "Cert:\CurrentUser\My" -Password $password -Exportable:$false
    if ($null -eq $cert) { throw "Signing certificate import failed." }
    $imported = $true
    $storePath = "Cert:\CurrentUser\My\$($cert.Thumbprint)"
    if ($cert.Thumbprint -ne $expectedThumbprint) { throw "Imported signing certificate does not match the configured thumbprint." }
    $now = Get-Date
    if ($cert.NotBefore -gt $now -or $cert.NotAfter -le $now) { throw "The Authenticode certificate is not currently valid." }
    $eku = @($cert.EnhancedKeyUsageList | ForEach-Object { $_.ObjectId.Value })
    if ($eku -notcontains "1.3.6.1.5.5.7.3.3") { throw "The configured certificate does not contain the Code Signing EKU." }
    $signtool = Get-SignTool
    $targets = @()
    if (-not $InstallerOnly) {
        $targets = @(
            Get-ChildItem -LiteralPath $root -File -Recurse |
            Where-Object { $_.Extension.ToLowerInvariant() -in @(".exe", ".dll", ".pyd") }
        )
        if ($targets.Count -eq 0) { throw "No native executable or library files were found to sign." }
    } elseif ([string]::IsNullOrWhiteSpace($InstallerPath)) {
        throw "-InstallerOnly requires -InstallerPath."
    }
    if (-not [string]::IsNullOrWhiteSpace($InstallerPath)) {
        if (-not (Test-Path -LiteralPath $InstallerPath -PathType Leaf)) { throw "Installer file does not exist: $InstallerPath" }
        $targets += Get-Item -LiteralPath $InstallerPath
    }

    $results = @()
    foreach ($target in $targets) {
        & $signtool sign /fd SHA256 /td SHA256 /tr $env:IUC_TIMESTAMP_SERVER /sha1 $expectedThumbprint /s My $target.FullName
        if ($LASTEXITCODE -ne 0) { throw "Authenticode signing failed for $($target.FullName) (exit $LASTEXITCODE)." }
        & $signtool verify /pa /all /v $target.FullName
        if ($LASTEXITCODE -ne 0) { throw "Authenticode verification failed for $($target.FullName) (exit $LASTEXITCODE)." }
        $signature = Get-AuthenticodeSignature -LiteralPath $target.FullName
        if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Thumbprint -ne $expectedThumbprint) {
            throw "PowerShell signature verification did not confirm the expected signer: $($target.FullName)"
        }
        $results += [ordered]@{
            path = $target.FullName
            sha256 = (Get-FileHash -LiteralPath $target.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
            signer_thumbprint = $signature.SignerCertificate.Thumbprint
            signer_subject = $signature.SignerCertificate.Subject
            signature_status = $signature.Status.ToString()
        }
    }
    $existingFiles = @()
    if (Test-Path -LiteralPath $AttestationPath -PathType Leaf) {
        try {
            $existing = Get-Content -LiteralPath $AttestationPath -Raw | ConvertFrom-Json
        } catch {
            throw "Existing signing attestation is invalid."
        }
        if ($existing.signing_status -ne "signed-and-verified" -or
            $existing.certificate_thumbprint -ne $cert.Thumbprint) {
            throw "Existing signing attestation belongs to a different or unverified signing certificate."
        }
        $existingFiles = @($existing.files)
    }
    foreach ($item in $results) {
        if (@($existingFiles | Where-Object { $_.path -eq $item.path }).Count -gt 0) {
            throw "Signing attestation already contains this file: $($item.path)"
        }
    }
    $allFiles = @($existingFiles) + @($results)
    $attestation = [ordered]@{
        schema_version = 1
        product = "Infinity Universal Converter"
        signing_status = "signed-and-verified"
        timestamp_server = $env:IUC_TIMESTAMP_SERVER
        certificate_thumbprint = $cert.Thumbprint
        certificate_subject = $cert.Subject
        certificate_not_after_utc = $cert.NotAfter.ToUniversalTime().ToString("o")
        signed_file_count = $allFiles.Count
        files = $allFiles
    }
    $attestationDirectory = Split-Path -Parent $AttestationPath
    New-Item -ItemType Directory -Path $attestationDirectory -Force | Out-Null
    $attestation | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $AttestationPath -Encoding UTF8
    Write-Host "Successfully signed and verified $($results.Count) native binaries/installer files."
}
finally {
    if ($null -ne $previewCert) { $previewCert.Dispose() }
    if ($null -ne $password) { $password.Dispose() }
    if ($imported -and (Test-Path -LiteralPath $storePath)) { Remove-Item -LiteralPath $storePath -Force -ErrorAction SilentlyContinue }
    Remove-Item -LiteralPath $pfxPath -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
    $env:IUC_SIGNING_CERT_PASSWORD = $null
    $env:IUC_SIGNING_CERT_PFX_BASE64 = $null
}
