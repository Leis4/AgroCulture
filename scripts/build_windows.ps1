# Сборка Windows-приложения Fiduce Agro (Tauri 2 + WebView2, release).
# Запуск: powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
python fiduce-agro\pack.py
if ($LASTEXITCODE -ne 0) { throw "pack.py failed" }
python scripts\build_desktop_ui.py
if ($LASTEXITCODE -ne 0) { throw "build_desktop_ui.py failed" }
if (-not $env:CARGO_TARGET_DIR) { $env:CARGO_TARGET_DIR = Join-Path $root "target" }
cargo build --manifest-path platforms\windows\Cargo.toml --release
if ($LASTEXITCODE -ne 0) { throw "cargo build failed" }
$exe = Join-Path $env:CARGO_TARGET_DIR "release\FiduceAgro.exe"
$outDir = Join-Path $root "dist\windows"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
Copy-Item -Force $exe (Join-Path $outDir "FiduceAgro.exe")
$hash = (Get-FileHash -Algorithm SHA256 (Join-Path $outDir "FiduceAgro.exe")).Hash
$size = (Get-Item (Join-Path $outDir "FiduceAgro.exe")).Length
Write-Host "FiduceAgro.exe: $size bytes, SHA256=$hash"
Write-Host "Output: $outDir\FiduceAgro.exe"
