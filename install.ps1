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
New-Item -ItemType Directory -Force -Path $installDir | Out-Null
$target = Join-Path $installDir "swarna.exe"

Write-Host "Downloading $asset $version"
Invoke-WebRequest -Uri $url -OutFile $target -UseBasicParsing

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
