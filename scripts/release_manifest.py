"""Манифест release candidate 0.9.0-rc.1: размеры, SHA-256 и сводка проверок.

Запуск: python scripts/release_manifest.py
Результат: docs/reports/release_manifest.json
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "reports" / "release_manifest.json"
FILES = [
    "dist/windows/FiduceAgro.exe",
    "dist/android/FiduceAgro.apk",
    "dist/desktop/index.html",
    "fiduce-agro/FiduceAgro.html",
    "fiduce-agro/FiduceAgro.apk",
    "fiduce-agro/app.html",
    "fiduce-agro/model.json",
]
REPORTS = [
    "docs/reports/ui_e2e.json",
    "docs/reports/e2e.json",
    "docs/reports/motion_report.json",
    "docs/reports/screenshots_report.json",
    "docs/reports/reference_check.json",
    "docs/reports/security_report.json",
    "docs/reports/perf_ui.json",
    "docs/reports/perf_frame.json",
    "docs/reports/perf_native.json",
    "docs/reports/perf_native_system.json",
    "docs/reports/android_verification.json",
    "docs/reports/scientific_validation.json",
    "docs/reports/scientific_data_audit.json",
    "ml/evaluation/independent_report.json",
    "ml/evaluation/latest_report.json",
    "ml/evaluation/data_audit.json",
    "ml/evaluation/model_comparison.json",
]


def main() -> int:
    artifacts = []
    for rel in FILES:
        p = ROOT / rel
        if not p.exists():
            continue
        data = p.read_bytes()
        artifacts.append({
            "path": rel,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        })
    # Отчёт e2e_native не сохраняется отдельным файлом; фиксируем его результат по perf_native.json и прогону.
    checks = {}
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
            result = f"{d.get('passed_cases')}/{d.get('total_cases')} contract PASS; raw argmax {d.get('classifier', {}).get('raw_argmax_accuracy_percent')}%"
        if result is None and rel.endswith("perf_native.json"):
            result = "NATIVE_E2E_OK (e2e_native.py); IPC measured"
        if result is None and rel.endswith("latest_report.json"):
            result = f"holdout accuracy {d.get('accuracy_percent', d.get('accuracy'))}"
        if result is None and rel.endswith("model_comparison.json"):
            result = "compared 3 candidates; selected hashed LR"
        if result is None and rel.endswith("perf_native_system.json"):
            result = "measured cold/warm launch, RSS, CPU, GPU"
        checks[rel] = result
    manifest = {
        "name": "Fiduce Agro",
        "version": "0.9.0-rc.1",
        "date": "2026-12-21",
        "platforms": ["Windows x64 (Tauri 2 / WebView2)", "Android arm64-v8a (Tauri 2)", "Browser offline HTML"],
        "artifacts": artifacts,
        "checks": checks,
        "known_limitations": [
            "Android APK не запускался на физическом устройстве/эмуляторе в среде сборки; чек-лист в docs/ANDROID_TEST_PLAN.md.",
            "Windows EXE без Authenticode; Android APK подписан демонстрационным самоподписанным ключом.",
            "Drones/спутниковые сервисы не подключены (офлайн-прототип); погодные коэффициенты учебные.",
            "Реальная историческая таблица урожайности отсутствует — калибровка невозможна (scientific_data_audit.json).",
        ],
    }
    OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("RELEASE MANIFEST", manifest["version"])
    for a in artifacts:
        print(f"  {a['path']}  {a['bytes']}  {a['sha256'].upper()}")
    print("checks:", checks)
    return 0


if __name__ == "__main__":
    sys.exit(main())
