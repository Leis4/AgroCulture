# Сборка Android APK (ARM64, release, подписанный) Fiduce Agro.
# Требуются переменные окружения для подписи:
#   FIDUCE_KEYSTORE, FIDUCE_KEY_ALIAS, FIDUCE_KEYSTORE_PASSWORD, FIDUCE_KEY_PASSWORD
# и инструменты (можно переопределить):
#   ANDROID_TOOLS_DIR (по умолчанию E:\KARDON_WORK\tools\android), TAURI_CLI (tauri.cmd)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$tools = if ($env:ANDROID_TOOLS_DIR) { $env:ANDROID_TOOLS_DIR } else { "E:\KARDON_WORK\tools\android" }
$tauri = if ($env:TAURI_CLI) { $env:TAURI_CLI } else { "E:\KARDON_WORK\tools\tauri-cli\node_modules\.bin\tauri.cmd" }
$jdk = if ($env:JAVA_HOME) { $env:JAVA_HOME } else { Join-Path $tools "jdk17" }
$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { Join-Path $tools "sdk" }
$ndk = if ($env:NDK_HOME) { $env:NDK_HOME } else { Join-Path $sdk "ndk\27.0.12077973" }
$env:JAVA_HOME = $jdk
$env:ANDROID_HOME = $sdk
$env:ANDROID_SDK_ROOT = $sdk
$env:NDK_HOME = $ndk
$env:ANDROID_NDK_HOME = $ndk
$env:Path = "$jdk\bin;$sdk\platform-tools;C:\Program Files\nodejs;$env:Path"
if (-not $env:CARGO_TARGET_DIR) { $env:CARGO_TARGET_DIR = "E:\KARDON_WORK\temp\opencode\agro-target" }
if (-not $env:FIDUCE_KEYSTORE -or -not $env:FIDUCE_KEYSTORE_PASSWORD) {
    throw "Задайте FIDUCE_KEYSTORE, FIDUCE_KEY_ALIAS, FIDUCE_KEYSTORE_PASSWORD, FIDUCE_KEY_PASSWORD"
}
Set-Location $root
python fiduce-agro\pack.py
if ($LASTEXITCODE -ne 0) { throw "pack.py failed" }
python scripts\build_desktop_ui.py
if ($LASTEXITCODE -ne 0) { throw "build_desktop_ui.py failed" }
python scripts\prepare_android.py
if ($LASTEXITCODE -ne 0) { throw "prepare_android.py failed" }
Set-Location (Join-Path $root "platforms\windows")
& $tauri android build --apk -t aarch64 --split-per-abi
if ($LASTEXITCODE -ne 0) { throw "tauri android build failed" }
$apk = Join-Path $root "platforms\windows\gen\android\app\build\outputs\apk\arm64\release\app-arm64-release.apk"
if (-not (Test-Path $apk)) {
    $apk = Get-ChildItem (Join-Path $root "platforms\windows\gen\android\app\build\outputs\apk\arm64") -Recurse -Filter "*.apk" |
        Where-Object { $_.Name -notmatch "unsigned" } | Select-Object -First 1 -ExpandProperty FullName
}
if (-not $apk -or -not (Test-Path $apk)) { throw "release APK не найден" }
$outDir = Join-Path $root "dist\android"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$dst = Join-Path $outDir "FiduceAgro.apk"
Copy-Item -Force $apk $dst
Copy-Item -Force $apk (Join-Path $root "fiduce-agro\FiduceAgro.apk")
$hash = (Get-FileHash -Algorithm SHA256 $dst).Hash
Write-Host "APK: $((Get-Item $dst).Length) bytes, SHA256=$hash"
Write-Host "Output: $dst"
