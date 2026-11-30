# Downloads the external tools that are bundled into YT-DLP-PRO.exe.
# Run from Windows PowerShell (the build_windows.bat script does this for you).
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$root = Split-Path -Parent $PSScriptRoot
$bin = Join-Path $root "bin"
New-Item -ItemType Directory -Force -Path $bin | Out-Null

function Download-File([string]$Url, [string]$Destination) {
    Write-Host "Downloading $Url"
    Invoke-WebRequest -Uri $Url -OutFile $Destination -UseBasicParsing
}

if (-not (Test-Path (Join-Path $bin "ffmpeg.exe")) -or -not (Test-Path (Join-Path $bin "ffprobe.exe"))) {
    $tmp = Join-Path $env:TEMP "ytdlp-pro-ffmpeg"
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    $zip = Join-Path $tmp "ffmpeg.zip"
    Download-File "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" $zip
    Expand-Archive -Path $zip -DestinationPath $tmp -Force

    $ffmpeg = Get-ChildItem $tmp -Recurse -Filter "ffmpeg.exe" | Select-Object -First 1
    $ffprobe = Get-ChildItem $tmp -Recurse -Filter "ffprobe.exe" | Select-Object -First 1
    if (-not $ffmpeg -or -not $ffprobe) {
        throw "FFmpeg archive did not contain ffmpeg.exe and ffprobe.exe."
    }
    Copy-Item $ffmpeg.FullName (Join-Path $bin "ffmpeg.exe") -Force
    Copy-Item $ffprobe.FullName (Join-Path $bin "ffprobe.exe") -Force
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "Bundled FFmpeg and FFprobe."
} else {
    Write-Host "FFmpeg and FFprobe already present in bin/."
}

if (-not (Test-Path (Join-Path $bin "deno.exe"))) {
    $tmp = Join-Path $env:TEMP "ytdlp-pro-deno"
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    $zip = Join-Path $tmp "deno.zip"
    Download-File "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip" $zip
    Expand-Archive -Path $zip -DestinationPath $tmp -Force

    $deno = Join-Path $tmp "deno.exe"
    if (-not (Test-Path $deno)) {
        throw "Deno archive did not contain deno.exe."
    }
    Copy-Item $deno (Join-Path $bin "deno.exe") -Force
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "Bundled Deno."
} else {
    Write-Host "Deno already present in bin/."
}

Write-Host ""
Write-Host "Bundled tools ready in $bin"
