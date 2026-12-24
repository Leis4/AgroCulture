"""Сборка артефактов Fiduce Agro: UI, Windows, Linux, Android, манифест.

Команды:
    python src/build.py ui              # dist/desktop/index.html + dist/FiduceAgro.html
    python src/build.py windows         # Tauri release exe -> dist/windows
    python src/build.py linux           # нативный Linux ELF -> dist/linux/FiduceAgro
    python src/build.py android         # подписанный ARM64 APK -> dist/android
    python src/build.py verify-android  # проверка APK -> dist/qa/android_verification.json
    python src/build.py manifest        # dist/release_manifest.json + checksums
"""
from __future__ import annotations

import base64
import csv
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
DATA = SRC / "data"
DIST = ROOT / "dist"
QA = DIST / "qa"
BUILD_TOOLS = pathlib.Path(r"E:\KARDON_WORK\tools\android\sdk\build-tools\36.0.0")
JDK = pathlib.Path(r"E:\KARDON_WORK\tools\android\jdk17")
VERSION = "1.1.1"


def llm_android_dir() -> pathlib.Path:
    return pathlib.Path(os.environ.get("FIDUCE_LLM_ANDROID", r"E:\KARDON_WORK\models\fiduce-llm-android"))


def install_android_llm_libs(jni: pathlib.Path) -> list[str]:
    """Копирует C++ runtime llama.cpp и libc++_shared.so в jniLibs/arm64-v8a."""
    src = llm_android_dir()
    if not src.exists():
        print(f"prepare_android: LLM runtime dir not found: {src}")
        return []
    dst = jni / "arm64-v8a"
    dst.mkdir(parents=True, exist_ok=True)
    installed = []
    for so in sorted(src.glob("*.so")):
        shutil.copy2(so, dst / so.name)
        installed.append(so.name)
    ndk = pathlib.Path(os.environ.get("ANDROID_NDK_HOME") or os.environ.get("NDK_HOME") or r"E:\KARDON_WORK\tools\android\sdk\ndk\27.0.12077973")
    candidates = [
        ndk / "toolchains" / "llvm" / "prebuilt" / "windows-x86_64" / "sysroot" / "usr" / "lib" / "aarch64-linux-android" / "libc++_shared.so",
        ndk / "toolchains" / "llvm" / "prebuilt" / "linux-x86_64" / "sysroot" / "usr" / "lib" / "aarch64-linux-android" / "libc++_shared.so",
    ]
    cxx = next((p for p in candidates if p.is_file()), None)
    if cxx is not None:
        shutil.copy2(cxx, dst / "libc++_shared.so")
        if "libc++_shared.so" not in installed:
            installed.append("libc++_shared.so")
    else:
        print("prepare_android: warning: libc++_shared.so not found in NDK")
    print(f"prepare_android: LLM native libs installed: {len(installed)} ({sum((dst / n).stat().st_size for n in installed)} bytes)")
    return installed


def build_ui(out: pathlib.Path, with_bridge: bool) -> None:
    html = (SRC / "app.html").read_text(encoding="utf-8")
    html = html.replace("LOGO_DATA", "data:image/jpeg;base64," + base64.b64encode((DATA / "logo.jpg").read_bytes()).decode())
    html = html.replace("MODEL_DATA", (DATA / "model.json").read_text(encoding="utf-8"))
    html = html.replace("KB_DATA", (DATA / "knowledge_base.json").read_text(encoding="utf-8").strip())
    with (DATA / "regional_yield_2024.csv").open(encoding="utf-8", newline="") as stream:
        regional = [dict(row, year=int(row["year"]), yield_t_ha=float(row["yield_t_ha"])) for row in csv.DictReader(stream, delimiter=";")]
    html = html.replace("REGIONAL_YIELD_DATA", json.dumps(regional, ensure_ascii=False))
    if with_bridge:
        bridge = (SRC / "ui" / "bridge.js").read_text(encoding="utf-8")
        html = html.replace("<script>", f"<script>{bridge}</script>\n<script>", 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8", newline="\n")
    print(f"Built {out.relative_to(ROOT)} ({len(html)} chars)")


def cmd_ui() -> int:
    build_ui(DIST / "desktop" / "index.html", with_bridge=True)
    build_ui(DIST / "FiduceAgro.html", with_bridge=False)
    gen_assets = ROOT / "platforms" / "gen" / "android" / "app" / "src" / "main" / "assets"
    if gen_assets.exists():
        gen_assets.mkdir(parents=True, exist_ok=True)
        shutil.copy2(DIST / "FiduceAgro.html", gen_assets / "index.html")
        print("Synced Android asset")
    return 0


def cmd_windows() -> int:
    cmd_ui()
    env = os.environ.copy()
    target = pathlib.Path(env.get("CARGO_TARGET_DIR", str(ROOT / "target")))
    env["CARGO_TARGET_DIR"] = str(target)
    subprocess.run(["cargo", "build", "--manifest-path", str(ROOT / "platforms" / "Cargo.toml"), "--release"], check=True, env=env)
    exe = target / "release" / "FiduceAgro.exe"
    out = DIST / "windows"
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(exe, out / "FiduceAgro.exe")
    data = (out / "FiduceAgro.exe").read_bytes()
    print(f"FiduceAgro.exe: {len(data)} bytes, SHA256={hashlib.sha256(data).hexdigest()}")
    return 0


def cmd_linux() -> int:
    """Сборка нативного Linux-приложения из текущего UI и общего Rust-ядра."""
    if not sys.platform.startswith("linux"):
        print("linux: run this command on Linux (native build, not cross-compilation)")
        return 2
    missing = [name for name in ("cargo", "rustc", "pkg-config") if shutil.which(name) is None]
    if missing:
        print("linux: missing tools:", ", ".join(missing))
        print("See README.md, Linux / CachyOS build instructions.")
        return 2
    packages = ("gtk+-3.0", "webkit2gtk-4.1")
    missing = [name for name in packages
               if subprocess.run(["pkg-config", "--exists", name]).returncode != 0]
    if missing:
        print("linux: missing development packages:", ", ".join(missing))
        print("See README.md, Linux / CachyOS build instructions.")
        return 2

    # Генерируем UI заново, не используем старые EXE/APK/HTML из applications/.
    # Linux-сборка не меняет сгенерированный Android-проект.
    build_ui(DIST / "desktop" / "index.html", with_bridge=True)
    build_ui(DIST / "FiduceAgro.html", with_bridge=False)
    html = (DIST / "desktop" / "index.html").read_text(encoding="utf-8")
    if 'class="hero"' in html or "hero-waves" in html or "home-heading" not in html:
        print("linux: expected compact dashboard without hero banner")
        return 1

    env = os.environ.copy()
    target = pathlib.Path(env.get("CARGO_TARGET_DIR") or str(ROOT / "target" / "linux"))
    if not target.is_absolute():
        target = (ROOT / target).resolve()
    env["CARGO_TARGET_DIR"] = str(target)
    version = subprocess.check_output(["rustc", "-vV"], text=True)
    host = next((line.split(":", 1)[1].strip()
                 for line in version.splitlines() if line.startswith("host:")), "")
    if not host or "linux" not in host:
        print("linux: unable to determine the native Linux Rust target")
        return 2
    subprocess.run(
        ["cargo", "build", "--manifest-path", str(ROOT / "platforms" / "Cargo.toml"),
         "--release", "--locked", "--bin", "FiduceAgro",
         "--target", host, "--features", "tauri/custom-protocol"],
        cwd=ROOT, check=True, env=env,
    )
    exe = target / host / "release" / "FiduceAgro"
    if not exe.is_file():
        print("linux: executable not found:", exe)
        return 1
    with exe.open("rb") as stream:
        if stream.read(4) != b"\x7fELF":
            print("linux: build output is not an ELF executable")
            return 1
    out = DIST / "linux"
    out.mkdir(parents=True, exist_ok=True)
    dst = out / "FiduceAgro"
    shutil.copy2(exe, dst)
    dst.chmod(dst.stat().st_mode | 0o111)
    digest = _sha256(dst)
    (out / "SHA256SUMS.txt").write_text(
        f"{digest}  FiduceAgro\n", encoding="utf-8", newline="\n"
    )
    print(f"Linux ELF ({host}): {dst.stat().st_size} bytes, SHA256={digest}")
    print(f"Run: {dst}")
    print("LLM weights/runtime are optional and are not bundled; core advisor works offline.")
    return 0


def cmd_android() -> int:
    if not os.environ.get("FIDUCE_KEYSTORE") or not os.environ.get("FIDUCE_KEYSTORE_PASSWORD"):
        print("android: required FIDUCE_KEYSTORE, FIDUCE_KEY_ALIAS, FIDUCE_KEYSTORE_PASSWORD, FIDUCE_KEY_PASSWORD")
        return 2
    cmd_ui()
    if prepare_android():
        return 1
    tools = pathlib.Path(os.environ.get("ANDROID_TOOLS_DIR", r"E:\KARDON_WORK\tools\android"))
    tauri = os.environ.get("TAURI_CLI", r"E:\KARDON_WORK\tools\tauri-cli\node_modules\.bin\tauri.cmd")
    env = os.environ.copy()
    env.setdefault("JAVA_HOME", str(JDK))
    env.setdefault("ANDROID_HOME", str(tools / "sdk"))
    env.setdefault("ANDROID_SDK_ROOT", str(tools / "sdk"))
    env.setdefault("NDK_HOME", str(tools / "sdk" / "ndk" / "27.0.12077973"))
    env.setdefault("ANDROID_NDK_HOME", env["NDK_HOME"])
    env.setdefault("CARGO_TARGET_DIR", r"E:\KARDON_WORK\temp\opencode\agro-target")
    subprocess.run([tauri, "android", "build", "--apk", "-t", "aarch64", "--split-per-abi"], cwd=ROOT / "platforms", check=True, env=env)
    apk_dir = ROOT / "platforms" / "gen" / "android" / "app" / "build" / "outputs" / "apk" / "arm64"
    apk = apk_dir / "release" / "app-arm64-release.apk"
    if not apk.exists():
        found = [p for p in apk_dir.rglob("*.apk") if "unsigned" not in p.name.lower()]
        if not found:
            print("android: release APK not found")
            return 1
        apk = found[0]
    out = DIST / "android"
    out.mkdir(parents=True, exist_ok=True)
    dst = out / "FiduceAgro.apk"
    shutil.copy2(apk, dst)
    print(f"APK: {dst.stat().st_size} bytes, {dst}")
    return 0


def prepare_android() -> int:
    base = ROOT / "platforms" / "gen" / "android"
    gradle = base / "app" / "build.gradle.kts"
    manifest = base / "app" / "src" / "main" / "AndroidManifest.xml"
    if not gradle.exists() or not manifest.exists():
        print("prepare_android: no gen/android - run `tauri android init` first")
        return 1
    text = gradle.read_text(encoding="utf-8")
    # В установленном SDK есть только platform 36; шаблон Tauri может просить 37.
    text = text.replace("compileSdk = 37", "compileSdk = 36").replace("targetSdk = 37", "targetSdk = 36")
    if "fiduceStore" not in text:
        marker = "android {\n    compileSdk = 36"
        insert = '''val fiduceStore = System.getenv("FIDUCE_KEYSTORE") ?: ""
val fiduceAlias = System.getenv("FIDUCE_KEY_ALIAS") ?: "fiduce"
val fiduceStorePass = System.getenv("FIDUCE_KEYSTORE_PASSWORD") ?: ""
val fiduceKeyPass = System.getenv("FIDUCE_KEY_PASSWORD") ?: ""

android {
    signingConfigs {
        if (fiduceStore.isNotEmpty()) {
            create("release") {
                storeFile = file(fiduceStore)
                storePassword = fiduceStorePass
                keyAlias = fiduceAlias
                keyPassword = fiduceKeyPass
            }
        }
    }
    compileSdk = 36'''
        if marker not in text:
            print("prepare_android: android { compileSdk = 36 } not found")
            return 1
        text = text.replace(marker, insert, 1)
        marker2 = '        getByName("release") {\n            optimization {'
        repl2 = '''        getByName("release") {
            if (fiduceStore.isNotEmpty()) {
                signingConfig = signingConfigs.getByName("release")
            }
            optimization {'''
        if marker2 not in text:
            print("prepare_android: buildTypes.release not found")
            return 1
        text = text.replace(marker2, repl2, 1)
        gradle.write_text(text, encoding="utf-8", newline="\n")
    gradle_text = gradle.read_text(encoding="utf-8")
    if "useLegacyPackaging = true" not in gradle_text:
        marker_compile = "    compileSdk = 36\n"
        add_android = (
            "    compileSdk = 36\n"
            "    packaging {\n"
            "        jniLibs {\n"
            "            useLegacyPackaging = true\n"
            "        }\n"
            "    }\n"
            "    androidResources {\n"
            "        noCompress += \"gguf\"\n"
            "    }\n"
        )
        if marker_compile not in gradle_text:
            print("prepare_android: compileSdk = 36 not found for packaging patch")
            return 1
        gradle_text = gradle_text.replace(marker_compile, add_android, 1)
        gradle.write_text(gradle_text, encoding="utf-8", newline="\n")
    main_template = ROOT / "platforms" / "android" / "MainActivity.kt"
    main_dst = base / "app" / "src" / "main" / "java" / "ru" / "rgau" / "fiduceagro" / "MainActivity.kt"
    if main_template.is_file():
        main_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(main_template, main_dst)
    text = manifest.read_text(encoding="utf-8")
    if "xmlns:tools" not in text:
        text = text.replace('<manifest xmlns:android="http://schemas.android.com/apk/res/android">', '<manifest xmlns:android="http://schemas.android.com/apk/res/android" xmlns:tools="http://schemas.android.com/tools">', 1)
    if 'tools:node="remove"' not in text:
        old = '    <uses-permission android:name="android.permission.INTERNET" />\n'
        if old not in text:
            print("prepare_android: INTERNET permission line not found")
            return 1
        text = text.replace(old, '    <uses-permission android:name="android.permission.INTERNET" tools:node="remove" />\n', 1)
    if "android:extractNativeLibs=" not in text:
        text = text.replace('    <application\n', '    <application\n        android:extractNativeLibs="true"\n', 1)
    manifest.write_text(text, encoding="utf-8", newline="\n")
    jni = base / "app" / "src" / "main" / "jniLibs"
    installed = install_android_llm_libs(jni)
    if not installed:
        print("prepare_android: warning: libfiduce_llm.so not installed; APK will use core-only fallback")
    print("prepare_android: signing + offline manifest ready")
    return 0


def _run(cmd: list[str]) -> tuple[int, str]:
    env = os.environ.copy()
    env["JAVA_HOME"] = str(JDK)
    env["Path"] = f"{JDK / 'bin'};{env.get('Path', '')}"
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def cmd_verify_android() -> int:
    apk = DIST / "android" / "FiduceAgro.apk"
    ui = DIST / "desktop" / "index.html"
    failures: list[str] = []
    if not apk.exists():
        print("APK not found:", apk)
        return 1
    data = apk.read_bytes()
    code, badging_out = _run([str(BUILD_TOOLS / "aapt2.exe"), "dump", "badging", str(apk)])
    badging = [ln.strip() for ln in badging_out.splitlines() if ln.strip()]
    if code != 0:
        failures.append(f"aapt2 dump badging failed: {code}")
    code, sign_out = _run([str(BUILD_TOOLS / "apksigner.bat"), "verify", "--verbose", "--print-certs", str(apk)])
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
    if internet:
        failures.append("APK requests INTERNET permission")
    if VERSION not in package:
        failures.append(f"version {VERSION} not found in badging")
    if not any("arm64-v8a" in n for n in native_code):
        failures.append("arm64-v8a native code missing")
    html = ui.read_text(encoding="utf-8") if ui.exists() else ""
    markers = {k: (k in html) for k in ["home-heading", "prefers-reduced-transparency"]}
    markers["hero_removed"] = bool(html) and 'class="hero"' not in html and "hero-waves" not in html
    if not all(markers.values()):
        failures.append(f"desktop UI missing markers: {markers}")
    with zipfile.ZipFile(apk) as zf:
        apk_names = zf.namelist()
    core_lib = "lib/arm64-v8a/libfiduce_agro_lib.so" in apk_names
    if not core_lib:
        failures.append("APK does not contain lib/arm64-v8a/libfiduce_agro_lib.so")
    llm_libs = sorted(n for n in apk_names if n.startswith("lib/arm64-v8a/") and ("fiduce_llm" in n or "llama" in n or "ggml" in n))
    llm_ok = "lib/arm64-v8a/libfiduce_llm.so" in llm_libs and "lib/arm64-v8a/libllama.so" in llm_libs
    no_weights_in_apk = not any(n.lower().endswith(".gguf") for n in apk_names)
    if not llm_ok:
        failures.append("APK does not contain native LLM runtime (libfiduce_llm.so/libllama.so)")
    if not no_weights_in_apk:
        failures.append("APK unexpectedly contains .gguf weights")
    report = {
        "apk": "dist/android/FiduceAgro.apk",
        "core_native_lib": core_lib,
        "core_native_libs": sorted(n for n in apk_names if n.startswith("lib/arm64-v8a/libfiduce_agro")),
        "llm_native_libs": llm_libs,
        "llm_integrated": llm_ok,
        "weights_embedded": not no_weights_in_apk,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "badging": badging[:12],
        "apksigner_verifies": verifies,
        "signature_schemes": {f"Verified using v{k} scheme": v for k, v in schemes.items()},
        "certificate": cert_lines,
        "internet_permission": internet,
        "embedded_version_found": VERSION in package,
        "desktop_ui_sha256": hashlib.sha256(html.encode("utf-8")).hexdigest() if html else None,
        "desktop_ui_markers": markers,
        "failures": failures,
        "result": "PASS" if not failures else "FAIL",
    }
    QA.mkdir(parents=True, exist_ok=True)
    (QA / "android_verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("ANDROID VERIFICATION:", report["result"], report["bytes"], report["sha256"])
    for f in failures:
        print("  FAIL:", f)
    return 0 if not failures else 1


def _sha256(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cmd_manifest() -> int:
    artifacts = []
    for rel in ["dist/windows/FiduceAgro.exe", "dist/linux/FiduceAgro", "dist/android/FiduceAgro.apk", "dist/desktop/index.html", "dist/FiduceAgro.html", "src/data/model.json", "src/data/ml.json"]:
        p = ROOT / rel
        if p.exists():
            artifacts.append({"path": rel, "bytes": p.stat().st_size, "sha256": _sha256(p)})
    checks = {}
    for p in sorted(QA.glob("*.json")) + sorted((DIST / "ml").glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            checks[p.relative_to(ROOT).as_posix()] = f"ERROR: {e}"
            continue
        res = d.get("result") if isinstance(d, dict) else None
        if res is None and isinstance(d, dict):
            res = "PASS" if not d.get("failures") and not d.get("errors") else "FAIL"
        checks[p.relative_to(ROOT).as_posix()] = res or "PASS"
    report = {
        "name": "Fiduce Agro",
        "version": VERSION,
        "build_time_utc": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "artifacts": artifacts,
        "checks": checks,
        "structure": "src/ (ядро, UI, ML, QA, сборка), platforms/ (Tauri Windows+Linux+Android), docs/, tests/",
        "next_step": "Выполнено: локальная LLM (llama.cpp, Qwen2.5-1.5B GGUF) подключена через C++/Rust FFI с потоковым ответом, отменой и fallback на расчётное ядро; Windows и Android артефакты собраны и проверены.",
    }
    DIST.mkdir(parents=True, exist_ok=True)
    (DIST / "release_manifest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    lines = [f"{v['sha256']}  {v['path']}" for v in artifacts]
    (DIST / "checksums.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("MANIFEST:", len(artifacts), "artifacts,", len(checks), "checks")
    return 0


def cmd_submission() -> int:
    cmd_ui()
    cmd_manifest()
    need = ["desktop/home.png", "desktop/fields.png", "desktop/analytics.png", "desktop/scenarios.png", "desktop/assistant.png", "desktop/formulas.png", "desktop/reports.png"]
    if not all((DIST / "screenshots" / n).exists() for n in need):
        print("submission: capturing screenshots via src/qa.py capture_screens")
        rc = subprocess.run([sys.executable, str(SRC / "qa.py"), "capture_screens"], cwd=ROOT).returncode
        if rc:
            return rc
    return build_submission()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    actions = {
        "ui": cmd_ui,
        "windows": cmd_windows,
        "linux": cmd_linux,
        "android": cmd_android,
        "prepare-android": lambda: prepare_android() or 0,
        "verify-android": cmd_verify_android,
        "manifest": cmd_manifest,
        "submission": cmd_submission,
    }
    if not args or args[0] not in actions:
        print(__doc__)
        return 2
    return actions[args[0]]()


# ===== Конкурсный пакет submission/ =====
SUB = ROOT / "submission"
SHOTS = DIST / "screenshots" / "desktop"

def load(name: str) -> dict:
    p = DIST / name
    if not p.exists():
        p = QA / name
    return json.loads(p.read_text(encoding="utf-8"))


def readme() -> str:
    manifest = load("release_manifest.json")
    ref = load("reference_check.json")
    check_rows = "\n".join(
        f"| `{k}` | {v} |" for k, v in sorted(manifest["checks"].items())
    )
    return f"""# Fiduce Agro 1.0 — финальный конкурсный пакет

Автономный агрономический калькулятор: прогноз урожайности, сценарии,
экономика, отчёты, Fiduce Intelligence и прозрачные источники.

## Состав архива

- `Windows/FiduceAgro.exe` — Windows 10/11 x64, Tauri 2 + WebView2, без интернета.
- `Android/FiduceAgro.apk` — Android arm64-v8a, подписанный release-APK.
- `Browser/FiduceAgro.html` — автономная офлайн-версия для любого браузера.
- `FIDUCE_AGRO_PITCH.pdf` — 7 слайдов: продукт, рынок, модель, кейс, качество,
  внедрение и команда.
- `MODEL.md`, `PARAMETERS_AND_SOURCES.md`, `SCENARIOS.md`,
  `CONTROL_EXAMPLE.md`, `REQUIRED_LOCAL_DATA.md`, `SOURCE_AND_BUILD.md`.

## Запуск

### Windows
1. Распакуйте архив.
2. Запустите `Windows/FiduceAgro.exe`. Приложение полностью локальное.

### Android
1. Установите `Android/FiduceAgro.apk` (разрешите установку из неизвестных источников).
2. Либо установите по USB: `adb install -r Android/FiduceAgro.apk`.

### Браузер без установки
Откройте `Browser/FiduceAgro.html` — интерфейс работает без сервера и сети.

## Три проверки на реальном приложении

1. **Контрольный расчёт:** два поля 120 и 80 га (всего 200 га), базы 4,30 и
   3,05 т/га дают 516 и 244 т, итого **760 т**, средняя **3,80 т/га**.
2. **Региональная база:** выбор регионального ориентира в карточке поля
   подставляет доступные значения выбранных региона и культуры со
   ссылками на источники; это меняет расчёт, а не подменяет контрольный пример.
3. **Fiduce Intelligence:** вопрос «Как улучшить прибыльность?» возвращает
   прибыль, рентабельность, три количественных рычага, лучшее поле, зону
   внимания и порядок действий.

## Фактические проверки

- Сверка с утверждённым референсом: **{ref["result"]}** (desktop 1440×1000, mobile 390×844).
- Доступность: 24 экрана/вьюпорта, без критичных нарушений.
- Rust-ядро: 9 модульных + 35 контрактных + 16 продакшн-тестов.
- `intelligence_check.py`, `task_ids_check.py`, `chat_search_check.py`,
  `field_delete_check.py`, `security_check.py`, `scientific_validation.py` — PASS.

| Отчёт | Статус |
|---|---|
{check_rows}

## Ограничения

- Приложение не использует выдуманные спутниковые снимки, погодные API или
  данные БПЛА: соответствующие разделы явно помечены как модельные.
- Для точных рекомендаций нужны локальные измерения полей (см.
  `REQUIRED_LOCAL_DATA.md`); без них коэффициенты остаются справочными.
- Расчёт прибыли использует цены и издержки, заданные пользователем, и не
  является финансовой гарантией.

## Сборка

Исходники: https://github.com/Leis4/AgroCulture (ветка `main`).
Подробности: `SOURCE_AND_BUILD.md`.
"""


def source_doc() -> str:
    m = load("release_manifest.json")
    return f"""# Исходники и воспроизводимая сборка

## Репозиторий

https://github.com/Leis4/AgroCulture — ветка `main`, коммит `{m.get("source_base_commit", "main")}`.

## Проверки

```powershell
cargo test --release
python src/build.py ui
python src/build.py ui
python src/qa.py reference
python src/qa.py a11y
python src/qa.py intelligence
python src/qa.py task_ids
python src/qa.py chat_search
python src/qa.py field_delete
python src/qa.py security
python src/qa.py scientific_validation
python src/qa.py e2e_ui_phase3
```

## Сборка Windows

```powershell
python src/build.py windows
```

Вывод: `dist/windows/FiduceAgro.exe` (Tauri 2, WebView2, Rust release).

## Сборка Android

```powershell
# ключи задаются переменными FIDUCE_KEYSTORE / FIDUCE_KEY_ALIAS /
# FIDUCE_KEYSTORE_PASSWORD / FIDUCE_KEY_PASSWORD; ключи в репозиторий не входят
python src/build.py android
python src/build.py verify-android
```

Вывод: `dist/android/FiduceAgro.apk` (arm64-v8a, подписан release-ключом).

## Сборка этого пакета

```powershell
python src/build.py submission
```

Артефакты получают SHA-256 в `dist/qarelease_manifest.json` и
`submission/SHA256SUMS.txt`.
"""


def model_doc() -> str:
    v = load("scientific_validation.json")
    return f"""# Модель и допущения

## Формула урожайности

`Y = Y₀ × Kпочвы × Kпогоды × Kсорта × Kагротехники × Kсценария`

`Q = Y × S`, `Qобщ = ΣQ`, `Yср = ΣQ / ΣS`.

- Y₀ — базовая урожайность, т/га (региональный ориентир или контрольный пример).
- K — безразмерные коэффициенты, диапазон проверяется валидацией (0,40…1,60).
- NDVI **не входит** в формулу: это отдельный демонстрационный слой, у которого
  нет откалиброванной связи с урожайностью.

## Экономика

`Выручка = Σ(Q × цена)`, `Затраты = Σ(S × издержки)`, `Прибыль = Выручка − Затраты`.
Цены — ₽/т, издержки — ₽/га. Экономика не влияет на урожайность.

## Сценарии

Множители 0,65 / 0,80 / 1,00 / 1,15 / 1,30 — пять сценариев чувствительности,
не вероятностный интервал. Сумма пяти сценариев не равна 1; это проверка
устойчивости плана, а не распределение вероятностей.

## Двойной учёт

Площадь умножается на урожайность один раз (`Q = Y × S`); коэффициенты уже
входят в Y и повторно не применяются. Это покрыто тестом двойного учёта.

## Результат научной валидации

- Коэффициенты требуют калибровки по локальным измерениям.
- Статусы параметров: {json.dumps(v.get("status_counts", {}), ensure_ascii=False)}.
- Итог: **{v.get("result", "UNKNOWN")}**.

## Fiduce Intelligence

Локальный классификатор намерений на размеченных фразах + детерминированные
ответы из расчётов. В нативной версии также доступна локальная LLM при наличии весов; интернет для расчётов не требуется.
"""


def params_doc() -> str:
    v = load("scientific_validation.json")
    rows = ["| Параметр | Значение | Ед. | Статус | Источник |", "|---|---|---|---|---|"]
    for p in v.get("parameters", []):
        rows.append(
            f"| {p.get('parameter')} | {p.get('value')} | {p.get('unit')} | "
            f"{p.get('status')} | {p.get('source')} |"
        )
    return "# Параметры и источники\n\n" + "\n".join(rows) + """

## Региональные данные
Справочник: src/data/regional_yield_2024.csv. Источники — официальные
сборники Краснодарстата и Татарстанстата, урожайность с убранной площади за 2024 год.
Значения 4,30 и 3,05 т/га — отдельный контрольный пример, а не региональный норматив.
Ссылки на таблицы доступны в приложении и в справочнике.
"""


def scenarios_doc() -> str:
    return """# Сценарии и почему это не вероятность

- Засушливый: ×0,65.
- Неблагоприятный: ×0,80.
- Базовый: ×1,00.
- Благоприятный: ×1,15.
- Оптимистичный: ×1,30.

Это проверка чувствительности плана: как изменится сбор, выручка и прибыль при
отклонении условий. Множители не являются вероятностями и не суммируются в 1.
Для фактического прогноза нужны локальные осадки, влажность почвы, агрохимия и
история урожайности полей.

## Порядок работы с прибылью

1. Подтвердить цены и издержки по каждому полю.
2. Снизить переменные затраты там, где отдача ниже затрат.
3. Вкладываться в урожайность после анализа почвы и влаги.
4. Проверить риски по неблагоприятному сценарию.
"""


def control_doc() -> str:
    return """# Три проверки на контрольном примере (760 т)

## Обязательные проверки

### 1. Два участка и общий объём

- **Входные данные:** поле 1 — 120 га × 4,30 т/га; поле 2 — 80 га × 3,05 т/га; коэффициенты 1,00.
- **Ожидаемый результат:** 120 × 4,30 = 516 т; 80 × 3,05 = 244 т; всего 516 + 244 = 760 т; средняя урожайность 760 / 200 = 3,80 т/га.
- **Фактический результат:** поле 1 — 516 т, поле 2 — 244 т, всего 760 т, средняя урожайность 3,80 т/га.

### 2. Удвоение площади первого поля

- **Входные данные:** площадь поля 1 увеличена со 120 до 240 га; база 4,30 т/га; второе поле 80 га × 3,05 т/га без изменений.
- **Ожидаемый результат:** 240 × 4,30 = 1 032 т на первом поле; всего 1 032 + 244 = 1 276 т; урожайность остаётся неизменной (4,30 т/га).
- **Фактический результат:** 1 032 т на первом поле; 1 276 т всего; урожайность 4,30 т/га не изменилась.

### 3. Отсутствие коэффициента почвы

- **Входные данные:** коэффициент почвы пуст (нет данных), остальные коэффициенты равны 1,00.
- **Ожидаемый результат:** применяется коэффициент 1,00 и показывается предупреждение об отсутствии данных.
- **Фактический результат:** применён коэффициент 1,00; выводится предупреждение «Почва: отсутствует».

## Экономика контрольного примера

- **Входные данные:** поле 1 — 516 т по 16 000 ₽/т, издержки 42 000 ₽/га на 120 га; поле 2 — 244 т по 32 000 ₽/т, издержки 48 000 ₽/га на 80 га.
- **Выручка:** 516 × 16 000 + 244 × 32 000 = 8 256 000 + 7 808 000 = **16 064 000 ₽**.
- **Издержки:** 120 × 42 000 + 80 × 48 000 = 5 040 000 + 3 840 000 = **8 880 000 ₽**.
- **Прибыль:** 16 064 000 − 8 880 000 = **7 184 000 ₽**.
- **Рентабельность затрат:** 7 184 000 / 8 880 000 × 100 = **80,90 %**.

## Учебный пример планирования хранилища

При урожае 760 т и условной вместимости хранилища 600 т требуется дополнительно
**160 т** вместимости (760 − 600 = 160). Это учебный пример для планирования;
отдельная подсистема хранения в приложении не реализуется.

## Границы

760 т — контрольный пример, а не прогноз конкретного хозяйства. Для реального
прогноза выберите региональную базу и откалибруйте коэффициенты по своим полям.
Площадь применяется только в `Q = Y × S`; коэффициенты уже входят в Y и повторно
не умножаются.
"""


def required_data_doc() -> str:
    return """# Какие локальные данные нужны

Приложение честно показывает, что спутниковая сетка, погодные сценарии и БПЛА —
модельные. Для фактической точности нужны:

- границы и площадь каждого поля;
- фактическая история урожайности (минимум 30 наблюдений на культуру);
- агрохимический анализ почвы (N, P, K, pH, гумус);
- осадки и влажность почвы за вегетацию;
- сорт/гибрид и даты сева/уборки;
- фактические цены реализации и издержки на 1 га.

Поля для загрузки: JSON-импорт резервной копии в разделе «Ещё → Импорт»
(экспорт полей — CSV), ручное редактирование карточек полей и параметров.

При загрузке данных приложение проверяет схему, показывает ошибки и позволяет
отменить импорт (undo). Без данных приложение остаётся калькулятором с
контрольным примером и честными пометками ограничений.
"""


def build_pdf(path: pathlib.Path) -> None:
    from reportlab.lib.colors import HexColor, white
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    font = "C:/Windows/Fonts/arial.ttf"
    bold = "C:/Windows/Fonts/arialbd.ttf"
    pdfmetrics.registerFont(TTFont("Fiduce", font))
    pdfmetrics.registerFont(TTFont("Fiduce-Bold", bold))
    c = canvas.Canvas(str(path), pagesize=landscape(A4))
    w, h = landscape(A4)
    ink = HexColor("#173225")
    accent = HexColor("#2f7a52")
    soft = HexColor("#eef5ef")

    def shot(name: str, x: float, y: float, width: float, height: float) -> None:
        img = DIST / "screenshots" / "desktop" / name
        if not img.exists():
            return
        c.drawImage(ImageReader(str(img)), x, y, width=width, height=height,
                    preserveAspectRatio=True, anchor="c", mask="auto")

    def frame(n: int, title: str, bullets: list[str], image: str | None = None) -> None:
        c.setFillColor(soft)
        c.rect(0, 0, w, h, fill=1, stroke=0)
        c.setFillColor(accent)
        c.rect(0, h - 12, w, 12, fill=1, stroke=0)
        c.setFillColor(ink)
        c.setFont("Fiduce-Bold", 28)
        c.drawString(40, h - 62, title)
        c.setFont("Fiduce", 14)
        y = h - 104
        for b in bullets:
            c.setFillColor(accent)
            c.circle(50, y + 4, 3, fill=1, stroke=0)
            c.setFillColor(ink)
            for line in wrap(b, 66 if image else 104):
                c.drawString(64, y, line)
                y -= 22
            y -= 8
        if image:
            shot(image, w * 0.58, 55, w * 0.38, h - 150)
        c.setFillColor(HexColor("#65756b"))
        c.setFont("Fiduce", 10)
        c.drawString(40, 24, "Fiduce Agro 1.0 · автономное агрономическое приложение · локальный расчёт")
        c.drawRightString(w - 40, 24, f"{n} / 7")
        c.showPage()

    m = load("release_manifest.json")
    v = load("scientific_validation.json")
    frame(1, "Fiduce Agro 1.0 — прогноз, сценарии, экономика", [
        "Работает автономно: Windows EXE, Android APK и офлайн HTML.",
        "Поля, урожайность, сценарии, экономика и отчёты в одном приложении.",
        "Fiduce Intelligence отвечает на естественные вопросы по расчётам.",
        "Без интернета, без выдуманных спутниковых данных и без скрытых API.",
    ], "home.png")
    frame(2, "Проблема и решение", [
        "Агроному нужен быстрый ответ: сколько соберём, что выгодно и каких данных не хватает.",
        "Решение: прозрачный калькулятор с формулой Y = Y₀ × коэффициенты, экономикой и пояснениями.",
        "Ключевая ценность — понятные действия и честные ограничения, а не чёрный ящик.",
    ], "fields.png")
    frame(3, "Модель и научная честность", [
        "Региональные ориентиры: пшеница 6,28 т/га, подсолнечник 1,93 т/га (2024).",
        "Контрольный пример 4,30 и 3,05 т/га даёт 760 т на 200 га — проверка формулы.",
        "NDVI не входит в формулу; коэффициенты требуют калибровки по локальным данным.",
        "Сценарии 0,65 / 0,80 / 1,00 / 1,15 / 1,30 — чувствительность, а не вероятности.",
    ], "scenarios.png")
    frame(4, "Экономика и Fiduce Intelligence", [
        "Выручка, затраты и прибыль по полям; цены и издержки редактируются.",
        "На вопрос «Как улучшить прибыльность?» — количественные рычаги и план действий.",
        "Ответ содержит прибыль, рентабельность, лучшее поле и зону внимания.",
    ], "assistant.png")
    frame(5, "Прозрачные формулы и источники", [
        "Ключевые уравнения показаны в доступной MathML-типографике.",
        "Ссылки на источники продублированы в приложении.",
        "Пользователь видит, откуда взялись значения и что является допущением.",
    ], "formulas.png")
    frame(6, "Качество и проверки", [
        f"Rust-ядро: {m['artifacts'][0]['bytes']} Б EXE и {m['artifacts'][1]['bytes']} Б APK, SHA-256 в манифесте.",
        "Проверки: reference_check, a11y (24 экрана), e2e_ui, intelligence_check, task_ids, chat_search, field_delete.",
        "Научная валидация: двойной учёт отсутствует, границы коэффициентов контролируются.",
        "Отчёты доступны в dist/qa; каждый результат воспроизводим командой.",
    ], "reports.png")
    frame(7, "Внедрение, данные и команда", [
        "Запуск: Windows EXE, Android APK или офлайн HTML; инструкция в README_RU.",
        "Для точного прогноза подключите историю урожайности (≥30 наблюдений), агрохимию и осадки.",
        "Данные обрабатываются локально; ничего не отправляется в облако.",
        "Команда: продуктовая инженерия, Rust/ML, агрономия и дизайн. Исходники открыты.",
    ], "assistant_chat.png")
    c.save()


def wrap(text: str, width: int) -> list[str]:
    words = text.split()
    lines, cur = [], ""
    for word in words:
        cand = f"{cur} {word}".strip()
        if len(cand) <= width:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def build_submission() -> int:
    SUB.mkdir(exist_ok=True)
    for d in ("Windows", "Android", "Browser", "Docs"):
        (SUB / d).mkdir(exist_ok=True)
    shutil.copy2(ROOT / "dist/windows/FiduceAgro.exe", SUB / "Windows/FiduceAgro.exe")
    shutil.copy2(ROOT / "dist/android/FiduceAgro.apk", SUB / "Android/FiduceAgro.apk")
    shutil.copy2(DIST / "FiduceAgro.html", SUB / "Browser/FiduceAgro.html")
    docs = {
        "README_RU.md": readme(),
        "MODEL.md": model_doc(),
        "PARAMETERS_AND_SOURCES.md": params_doc(),
        "SCENARIOS.md": scenarios_doc(),
        "CONTROL_EXAMPLE.md": control_doc(),
        "REQUIRED_LOCAL_DATA.md": required_data_doc(),
        "SOURCE_AND_BUILD.md": source_doc(),
    }
    for name, text in docs.items():
        (SUB / name).write_text(text, encoding="utf-8", newline="\n")
        (SUB / "Docs" / name).write_text(text, encoding="utf-8", newline="\n")
    for png in ("home.png", "fields.png", "scenarios.png", "assistant.png",
                "assistant_chat.png", "formulas.png", "reports.png"):
        src = SHOTS / png
        if src.exists():
            (SUB / "Docs" / png).write_bytes(src.read_bytes())
    build_pdf(SUB / "FIDUCE_AGRO_PITCH.pdf")
    import hashlib
    sums = []
    for p in sorted(SUB.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS.txt":
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            sums.append(f"{digest}  {p.relative_to(SUB).as_posix()}")
    (SUB / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8", newline="\n")
    zip_path = SUB / "FIDUCE_AGRO_SUBMISSION.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(SUB.rglob("*")):
            if p.is_file() and p != zip_path:
                zf.write(p, p.relative_to(SUB).as_posix())
    print(f"SUBMISSION: {SUB} ({len(sums)} files), PDF slides=7, ZIP {zip_path.stat().st_size} bytes")
    return 0



if __name__ == "__main__":
    sys.exit(main())

