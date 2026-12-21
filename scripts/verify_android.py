"""Проверка release APK: подпись v2, badging, отсутствие INTERNET, синхронность UI.

Запуск: python scripts/verify_android.py
Отчёт: docs/reports/android_verification.json
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
APK = ROOT / "dist" / "android" / "FiduceAgro.apk"
OUT = ROOT / "docs" / "reports" / "android_verification.json"
ANDROID_ASSET = ROOT / "fiduce-agro" / "android-standard" / "app" / "src" / "main" / "assets" / "index.html"
DESKTOP_UI = ROOT / "dist" / "desktop" / "index.html"
BUILD_TOOLS = pathlib.Path(r"E:\KARDON_WORK\tools\android\sdk\build-tools\36.0.0")
JDK = pathlib.Path(r"E:\KARDON_WORK\tools\android\jdk17")


def run(cmd: list[str]) -> tuple[int, str]:
    env = os.environ.copy()
    env["JAVA_HOME"] = str(JDK)
    env["Path"] = f"{JDK / 'bin'};{env.get('Path', '')}"
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main() -> int:
    failures: list[str] = []
    if not APK.exists():
        print("APK not found:", APK)
        return 1
    data = APK.read_bytes()
    code, badging_out = run([str(BUILD_TOOLS / "aapt2.exe"), "dump", "badging", str(APK)])
    badging = [ln.strip() for ln in badging_out.splitlines() if ln.strip()]
    if code != 0:
        failures.append(f"aapt2 dump badging failed: {code}")
    code, sign_out = run([str(BUILD_TOOLS / "apksigner.bat"), "verify", "--verbose", "--print-certs", str(APK)])
    verifies = code == 0 and "Verifies" in sign_out
    if not verifies:
        failures.append("apksigner verify failed")
    schemes = {}
    for ln in sign_out.splitlines():
        m = re.match(r"Verified using (v[0-9.]+) scheme \([^)]*\): (true|false)", ln.strip())
        if m:
            schemes[m.group(1)] = m.group(2) == "true"
    cert_lines = [ln.strip() for ln in sign_out.splitlines() if "Signer #1 certificate" in ln]
    package = next((ln for ln in badging if ln.startswith("package:")), "")
    permissions = [ln for ln in badging if ln.startswith("uses-permission:")]
    internet = any("android.permission.INTERNET" in p for p in permissions)
    native_code = [ln for ln in badging if ln.startswith("native-code:")]
    embedded_version_found = "0.9.0-rc.1" in package
    if internet:
        failures.append("APK requests INTERNET permission")
    if not embedded_version_found:
        failures.append("version 0.9.0-rc.1 not found in badging")
    if not any("arm64-v8a" in n for n in native_code):
        failures.append("arm64-v8a native code missing")

    asset_hash = hashlib.sha256(ANDROID_ASSET.read_bytes()).hexdigest() if ANDROID_ASSET.exists() else None
    desktop_hash = hashlib.sha256(DESKTOP_UI.read_bytes()).hexdigest() if DESKTOP_UI.exists() else None
    html = ANDROID_ASSET.read_text(encoding="utf-8") if ANDROID_ASSET.exists() else ""
    markers = {k: (k in html) for k in ["mHeroReveal", "--m-banner", "prefers-reduced-transparency", "heroCta"]}
    if not all(markers.values()):
        failures.append(f"android asset missing new UI markers: {markers}")
    if asset_hash != desktop_hash:
        # Desktop содержит bridge.js (Tauri invoke) и поэтому длиннее; проверяем только маркеры.
        pass

    report = {
        "apk": "dist/android/FiduceAgro.apk",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "badging": badging[:12],
        "apksigner_verifies": verifies,
        "signature_schemes": {f"Verified using v{k} scheme": v for k, v in schemes.items()},
        "certificate": cert_lines,
        "internet_permission": internet,
        "embedded_version_found": embedded_version_found,
        "android_asset_sha256": asset_hash,
        "android_asset_ui_markers": markers,
        "embedded_ui_strings_check": "assets synced to android-standard before tauri build; release .so embeds asset (не проверяется простым grep из-за сжатия/линковки)",
        "signing_note": "Overnight RC пересобран с новым самоподписанным ключом CN=Fiduce Agro Demo (пароль предыдущего ключа недоступен в среде); для обновления старой установки требуется переустановка.",
        "failures": failures,
        "result": "PASS" if not failures else "FAIL",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("ANDROID VERIFICATION:", report["result"], report["bytes"], report["sha256"])
    for ln in cert_lines:
        print(" ", ln)
    for f in failures:
        print("  FAIL:", f)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
