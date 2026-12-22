# Install the latest SWARNA standalone binary on Windows.
#
# Usage (PowerShell):
#   irm https://raw.githubusercontent.com/basanta-codexa/SWARNA-programming-language/main/install.ps1 | iex
#
# Environment variables:
#   SWARNA_VERSION        install a specific tag, for example v0.4.0
#   SWARNA_INSTALL_DIR    install somewhere other than %LOCALAPPDATA%\Programs\swarna
#   SWARNA_ADD_TO_PATH    set to 1 to add the install directory to your user PATH

$ErrorActionPreference = "Stop"

$repo = "basanta-codexa/SWARNA-programming-language"
$asset = "swarna-windows-x86_64.exe"
$version = $env:SWARNA_VERSION
$installDir = if ($env:SWARNA_INSTALL_DIR) {
    $env:SWARNA_INSTALL_DIR
} else {
    Join-Path $env:LOCALAPPDATA "Programs\swarna"
}

if (-not $version) {
    $latest = Invoke-RestMethod `
        -Uri "https://api.github.com/repos/$repo/releases/latest" `
        -Headers @{ "User-Agent" = "swarna-installer" }
    $version = $latest.tag_name
}
if (-not $version) {
    throw "Could not determine the latest SWARNA release. Set SWARNA_VERSION to choose one."
}

$url = "https://github.com/$repo/releases/download/$version/$asset"
$checksumsUrl = "https://github.com/$repo/releases/download/$version/SHA256SUMS"
$target = Join-Path $installDir "swarna.exe"

$tempDir = Join-Path ([IO.Path]::GetTempPath()) ("swarna-install-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $tempDir | Out-Null
try {
    $download = Join-Path $tempDir $asset
    $checksumsPath = Join-Path $tempDir "SHA256SUMS"

    Write-Host "Downloading $asset $version"
    Invoke-WebRequest -Uri $url -OutFile $download -UseBasicParsing
    Write-Host "Downloading SHA256SUMS $version"
    Invoke-WebRequest -Uri $checksumsUrl -OutFile $checksumsPath -UseBasicParsing

    $expected = $null
    foreach ($line in Get-Content -Path $checksumsPath) {
        $parts = $line.Trim() -split '\s+', 2
        if ($parts.Count -ne 2) {
            continue
        }
        $name = $parts[1].TrimStart([char]'*')
        if ($name -eq $asset) {
            $expected = $parts[0].ToLowerInvariant()
            break
        }
    }
    if (-not $expected) {
        throw "SHA256SUMS does not list $asset."
    }

    $actual = (Get-FileHash -Path $download -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $expected) {
        throw "Checksum verification failed for $asset (expected $expected, got $actual)."
    }

    New-Item -ItemType Directory -Force -Path $installDir | Out-Null
    Move-Item -Force -Path $download -Destination $target
} finally {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $tempDir
}

if ($env:SWARNA_ADD_TO_PATH -eq "1") {
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $entries = @($userPath -split ";" | Where-Object { $_ })
    if ($entries -notcontains $installDir) {
        [Environment]::SetEnvironmentVariable("Path", ($entries + $installDir) -join ";", "User")
        Write-Host "Added $installDir to your user PATH. Restart your terminal to use it."
    }
}

& $target --version
Write-Host "Installed $target"
