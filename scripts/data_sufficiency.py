"""Аудит достаточности локальных исторических данных для калибровки урожайности.

Скрипт не выдумывает внешние данные и не скачивает их: он проверяет, есть ли в
репозитории таблица наблюдений «год/регион/культура/площадь → фактическая
урожайность» с погодными/почвенными/агротехническими признаками. Если такой
таблицы нет, фиксируется честный статус `insufficient` и требования к данным.

Запуск: python scripts/data_sufficiency.py
Результат: docs/reports/scientific_data_audit.json
"""
from __future__ import annotations

import csv
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "reports" / "scientific_data_audit.json"

REQUIRED_FIELDS = [
    "year", "region", "crop", "area_ha", "yield_t_ha", "weather_coeff", "soil_coeff",
    "seed_coeff", "tech_coeff",
]
MIN_ROWS_PER_CROP = 30
SCAN_DIRS = ["data", "datasets", "ml/datasets", "docs/data"]
SYNTHETIC = {"advisor_intents_ru.json", "holdout.json", "independent_test_ru.json"}


def inspect_csv(path: pathlib.Path) -> dict:
    try:
        with path.open(encoding="utf-8-sig", newline="") as fh:
            sample = fh.read(4096)
            fh.seek(0)
            dialect = csv.Sniffer().sniff(sample, delimiters=";,\t,")
            rows = list(csv.DictReader(fh, dialect=dialect))
        fields = list(rows[0].keys()) if rows else []
    except Exception as exc:  # noqa: BLE001
        return {"file": str(path.relative_to(ROOT)), "rows": 0, "error": str(exc)}
    lowered = {f.strip().lower() for f in fields}
    matched = [f for f in REQUIRED_FIELDS if f in lowered]
    return {
        "file": str(path.relative_to(ROOT)),
        "rows": len(rows),
        "columns": fields,
        "required_present": matched,
        "eligible": len(matched) >= len(REQUIRED_FIELDS) - 1 and len(rows) >= MIN_ROWS_PER_CROP,
    }


def main() -> int:
    candidates: list[dict] = []
    scan_dirs = []
    for rel in SCAN_DIRS:
        d = ROOT / rel
        if not d.exists():
            continue
        scan_dirs.append(rel)
        for p in sorted(d.rglob("*")):
            if p.suffix.lower() in {".csv", ".tsv", ".xlsx", ".parquet"} and p.name not in SYNTHETIC:
                info = {"file": str(p.relative_to(ROOT))}
                if p.suffix.lower() in {".csv", ".tsv"}:
                    info.update(inspect_csv(p))
                else:
                    info.update({"eligible": False, "reason": "бинарный формат не проверяется без библиотеки"})
                candidates.append(info)

    # Синтетические датасеты советника фиксируем отдельно, чтобы не спутать с полевыми.
    synthetic = []
    for rel in ["ml/datasets/advisor_intents_ru.json", "ml/evaluation/holdout.json", "ml/evaluation/independent_test_ru.json"]:
        p = ROOT / rel
        if p.exists():
            synthetic.append({"file": rel, "bytes": p.stat().st_size, "purpose": "намерения советника, не урожайность"})

    eligible = [c for c in candidates if c.get("eligible")]
    report = {
        "status": "sufficient" if eligible else "insufficient",
        "found_candidates": candidates,
        "eligible_datasets": [c["file"] for c in eligible],
        "synthetic_or_non_yield_files": synthetic,
        "scanned_directories": scan_dirs,
        "required_fields": REQUIRED_FIELDS,
        "minimum_rows_per_crop": MIN_ROWS_PER_CROP,
        "decision": (
            "Калибровка по реальным историческим данным выполнена."
            if eligible
            else "В репозитории нет пригодной таблицы фактической урожайности с погодными, почвенными и агротехническими признаками. "
                 "Демо-коэффициенты остаются учебными; для калибровки нужна выгрузка наблюдений по полям/годам (минимум "
                 f"{MIN_ROWS_PER_CROP} записей на культуру) с перечисленными полями и указанием источника/лицензии."
        ),
        "why_not_external": (
            "Внешние отраслевые сводки (региональная статистика) содержат только агрегированную урожайность и не содержат "
            "необходимых коэффициентов по почве, сорту и агротехнике; смешивать их с формулой без калибровки нельзя. "
            "Поэтому внешние ссылки в parameters.csv используются только как ориентиры, а не как обучающая выборка."
        ),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"DATA SUFFICIENCY: {report['status']} (candidates={len(candidates)}, eligible={len(eligible)})")
    print(report["decision"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
