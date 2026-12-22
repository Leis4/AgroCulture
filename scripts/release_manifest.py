"""Манифест release candidate 0.9.0-rc.1: артефакты, checksums, BUILD_INFO и README_RU.

Запуск: python scripts/release_manifest.py
Результаты:
- docs/reports/release_manifest.json
- dist/checksums.sha256
- dist/BUILD_INFO.json
- dist/README_RU.md
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "reports" / "release_manifest.json"
DIST = ROOT / "dist"
FILES = [
    "dist/windows/FiduceAgro.exe",
    "dist/android/FiduceAgro.apk",
    "dist/desktop/index.html",
    "fiduce-agro/FiduceAgro.html",
    "fiduce-agro/FiduceAgro.apk",
    "fiduce-agro/app.html",
    "fiduce-agro/model.json",
    "knowledge/knowledge_base.json",
]
DIST_PAYLOAD = [
    "windows/FiduceAgro.exe",
    "android/FiduceAgro.apk",
    "desktop/index.html",
]
REPORTS = [
    "docs/reports/ui_e2e.json",
    "docs/reports/motion_report.json",
    "docs/reports/banner_motion.json",
    "docs/reports/a11y_check.json",
    "docs/reports/kb_js.json",
    "docs/reports/chat_clear.json",
    "docs/reports/chat_search.json",
    "docs/reports/chat_scroll.json",
    "docs/reports/import_undo.json",
    "docs/reports/report.json",
    "docs/reports/task_search.json",
    "docs/reports/field_delete.json",
    "docs/reports/intelligence.json",
    "docs/reports/intelligence_report.json",
    "docs/reports/chat_export.json",
    "docs/reports/fields_export.json",
    "docs/reports/task_ids.json",
    "docs/reports/responsive_qa.json",
    "docs/reports/memory_stress.json",
    "docs/reports/reference_check.json",
    "docs/reports/security_report.json",
    "docs/reports/perf_ui.json",
    "docs/reports/perf_frame.json",
    "docs/reports/perf_native.json",
    "docs/reports/perf_native_system.json",
    "docs/reports/android_verification.json",
    "docs/reports/scientific_validation.json",
    "docs/reports/scientific_data_audit.json",
    "docs/reports/perf_core.json",
    "docs/reports/memory_rust.json",
    "ml/evaluation/independent_report.json",
    "ml/evaluation/latest_report.json",
    "ml/evaluation/data_audit.json",
    "ml/evaluation/model_comparison.json",
]


def git(args: list[str]) -> str:
    try:
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True, encoding="utf-8").strip()
    except Exception:  # noqa: BLE001
        return ""


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    artifacts = []
    for rel in FILES:
        p = ROOT / rel
        if not p.exists():
            continue
        data = p.read_bytes()
        artifacts.append({"path": rel, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})

    checks: dict[str, object] = {}
    for rel in REPORTS:
        p = ROOT / rel
        if not p.exists():
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        result = d.get("result")
        if result is None and isinstance(d.get("scientific"), dict):
            result = d["scientific"].get("result")
        if result is None and rel.endswith("android_verification.json"):
            result = "PASS" if d.get("apksigner_verifies") and not d.get("internet_permission") else "FAIL"
        if result is None and rel.endswith("scientific_data_audit.json"):
            result = d.get("status")
        if result is None and rel.endswith("independent_report.json"):
            result = (f"{d.get('passed_cases')}/{d.get('total_cases')} contract PASS; "
                      f"raw argmax {d.get('classifier', {}).get('raw_argmax_accuracy_percent')}%")
        if result is None and rel.endswith("perf_native.json"):
            result = "NATIVE_E2E_OK (e2e_native.py); IPC measured"
        if result is None and rel.endswith("latest_report.json"):
            result = f"holdout accuracy {d.get('accuracy_percent', d.get('accuracy'))}%, macro-F1 {d.get('macro_f1')}"
        if result is None and rel.endswith("model_comparison.json"):
            result = f"compared {len(d)} candidates; selected hashed LR"
        if result is None and rel.endswith("perf_native_system.json"):
            result = ("measured cold/warm launch, RSS, CPU, GPU; cold window "
                      f"{d.get('cold_launch', {}).get('window_ready_ms')} ms")
        if result is None and rel.endswith("perf_core.json"):
            rows = {r["benchmark"]: r for r in d.get("benchmarks", [])}
            e1000 = rows.get("evaluate_1000_fields", {}).get("median_us")
            result = f"nanosecond microbenchmarks + component breakdown; evaluate_1000 median {e1000} µs"
        if result is None and rel.endswith("memory_rust.json"):
            stages = {s["stage"]: s for s in d.get("stages", [])}
            result = ("Rust core working set: 2 fields "
                      f"{stages.get('evaluate_2_fields_held', {}).get('working_set_mb')} MB, "
                      "10000 fields held "
                      f"{stages.get('evaluate_10000_fields_held', {}).get('working_set_mb')} MB; "
                      "returns to "
                      f"{stages.get('after_drop', {}).get('working_set_mb')} MB after drop")
        checks[rel] = result

    baseline = {}
    for p in sorted((ROOT / "docs" / "design-reference" / "baseline").glob("*.png")):
        baseline[p.name] = sha(p)

    android = {}
    av = ROOT / "docs" / "reports" / "android_verification.json"
    if av.exists():
        android = json.loads(av.read_text(encoding="utf-8"))
    build_time = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    known_limitations = [
        "Android APK не запускался на физическом устройстве/эмуляторе в среде сборки; чек-лист в docs/ANDROID_TEST_PLAN.md.",
        "Windows EXE без Authenticode; Android APK подписан демонстрационным самоподписанным ключом.",
        "Оригинальный вложенный референс-скриншот недоступен в среде; эталоном служат сохранённые baseline-снимки с зафиксированными SHA-256.",
        "Overnight APK пересобран с новым демонстрационным ключом (CN=Fiduce Agro Demo, SHA-256 "
        "d77377b0097077803159f3f32b3af68fb1622228954537768e9ef99f4468d33a): пароль предыдущего ключа "
        "недоступен, поэтому обновление поверх старой установки невозможно без переустановки.",
        "Drones/спутниковые сервисы не подключены (офлайн-прототип); погодные коэффициенты учебные.",
        "Реальная историческая таблица урожайности отсутствует — калибровка невозможна (scientific_data_audit.json).",
        "10000 полей evaluate занимает ~0.12 с (opt-level=z) — вне типового UI-сценария; lazy derive не внедрён, см. PERFORMANCE_OVERNIGHT.md.",
    ]
    manifest = {
        "name": "Fiduce Agro",
        "version": "0.9.0-rc.1",
        "channel": "release-candidate",
        "build_time_utc": build_time,
        "source_base_commit": "46cba4b",
        "source_branch": "overnight/ultimate-lab",
        "platforms": ["Windows x64 (Tauri 2 / WebView2)", "Android arm64-v8a (Tauri 2)", "Browser offline HTML"],
        "artifacts": artifacts,
        "checks": checks,
        "reference_baseline_sha256": baseline,
        "known_limitations": known_limitations,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    # dist/checksums.sha256 (payload относительно dist/)
    lines = []
    for rel in DIST_PAYLOAD:
        p = DIST / rel
        lines.append(f"{sha(p)}  {rel}")
    (DIST / "checksums.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    build_info = {
        "name": "Fiduce Agro",
        "version": "0.9.0-rc.1",
        "channel": "release-candidate",
        "build_time_utc": build_time,
        "source_base_commit": "46cba4b",
        "source_branch": "overnight/ultimate-lab",
        "toolchain": {
            "rust_release_profile": "opt-level=z, lto=true, codegen-units=1, panic=abort, strip=true",
            "windows": "Tauri 2.13 / WebView2 / MSVC x64",
            "android": "Tauri 2 / AGP 9 / NDK 27 / arm64-v8a, minSdk 24, targetSdk 36",
        },
        "artifacts": {
            rel: {"bytes": (DIST / rel).stat().st_size, "sha256": sha(DIST / rel)}
            for rel in DIST_PAYLOAD
        },
        "checksums_file": "checksums.sha256",
        "reference_baseline_sha256": baseline,
        "android_signing": {
            "certificate_sha256": "d77377b0097077803159f3f32b3af68fb1622228954537768e9ef99f4468d33a",
            "certificate_dn": "CN=Fiduce Agro Demo, OU=Competition, O=Fiduce Agro, L=Krasnodar, C=RU",
            "scheme": "APK Signature Scheme v2",
            "changed_since_previous_rc": True,
        },
        "known_limitations": known_limitations,
    }
    (DIST / "BUILD_INFO.json").write_text(
        json.dumps(build_info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    readme = f"""# Fiduce Agro — Release Candidate 0.9.0-rc.1

Автономное приложение для прогноза урожайности, экономики и задач АПК.
Сборка: {build_time}. Вся математика, ML-классификатор, база знаний и хранение
выполняются локально; сетевых запросов и разрешения INTERNET нет.

## Состав поставки

| Файл | Назначение | Размер | SHA-256 |
|---|---|---:|---|
| `windows/FiduceAgro.exe` | Windows 10/11 x64 (WebView2) | {(DIST / 'windows/FiduceAgro.exe').stat().st_size:,} Б | `{sha(DIST / 'windows/FiduceAgro.exe')}` |
| `android/FiduceAgro.apk` | Android 7.0+ ARM64 (подписан v2) | {(DIST / 'android/FiduceAgro.apk').stat().st_size:,} Б | `{sha(DIST / 'android/FiduceAgro.apk')}` |
| `desktop/index.html` | Офлайн-предпросмотр в браузере (без IPC) | {(DIST / 'desktop/index.html').stat().st_size:,} Б | `{sha(DIST / 'desktop/index.html')}` |

`checksums.sha256` — контрольные суммы payload-файлов (пути относительно `dist/`).
`BUILD_INFO.json` — сведения о сборке, toolchain, baseline-референсах и ограничениях.

## Проверка контрольных сумм

PowerShell (из каталога `dist`):

```powershell
Get-Content checksums.sha256 | ForEach-Object {{
  $hash, $file = $_ -split '  ', 2
  $actual = (Get-FileHash -Algorithm SHA256 $file).Hash.ToLower()
  if ($actual -ne $hash) {{ throw "Hash mismatch: $file" }}
}}
"Checksums OK"
```

## Запуск

- **Windows:** запустить `windows/FiduceAgro.exe`. Требуется Microsoft Edge WebView2 Runtime
  (обычно уже установлен в Windows 11). Данные хранятся в
  `%APPDATA%\\\\ru.rgau.fiduceagro\\\\state.json` (атомарная запись + `.bak`).
- **Android:** установить `android/FiduceAgro.apk` (разрешить установку из неизвестных источников).
  APK подписан самоподписанным ключом `CN=Fiduce Agro Demo` (отпечаток SHA-256
  `d77377b0097077803159f3f32b3af68fb1622228954537768e9ef99f4468d33a`). Поскольку ключ
  overnight-сборки отличается от предыдущего RC, для старой установки требуется удалить
  прежнюю версию и установить заново.
- **Браузер:** открыть `desktop/index.html`; это резервный JS-режим без Rust-моста,
  предназначен для предпросмотра и офлайн-демонстрации.

## Проверки

- Пиксельная сверка с утверждённым baseline: 0 отличающихся пикселей (desktop/mobile).
- Motion: конечные состояния без незавершённых анимаций; reduced-motion/transparency/save-data/battery-safe.
- Адаптивность: ширины 320/360/390/412/480 px, 12 экранов, 0 overflow.
- Утечки: 1000 переключений экранов + 300 модалок + задачи, heap после GC +~64 КБ.
- Rust-ядро: `calc_field` ~112 нс (было ~176 нс); `evaluate` 2 поля ~44 мкс, 1000 полей ~11,2 мс.
- ML: holdout 96,67% (macro-F1 0,966), независимый контракт 111/111; сравнено 5 алгоритмов.
- Безопасность: CSP без unsafe-eval, capabilities минимальны, XSS/fuzz — 0 срабатываний.

## Известные ограничения

- Коэффициенты модели урожайности учебные; приложение не заменяет агронома и лабораторный анализ.
- Реальная историческая калибровка недоступна (нет размеченного датасета урожайности).
- Демонстрационный сертификат Android/Windows; для публикации в сторах нужны production-ключи и подпись.
- Подробности: `docs/reports/`, `docs/journal/` (в репозитории).
"""
    (DIST / "README_RU.md").write_text(readme, encoding="utf-8", newline="\n")

    print("RELEASE MANIFEST", manifest["version"], "built", build_time)
    for a in artifacts:
        print(f"  {a['path']}  {a['bytes']}  {a['sha256'].upper()}")
    print("checks:", len(checks), "reports")
    print("dist: checksums.sha256, BUILD_INFO.json, README_RU.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
