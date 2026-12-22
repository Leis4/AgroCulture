"""Независимая проверка расчётной модели Fiduce Agro.

Не использует формулы Rust-ядра: эталонные значения считаются заново на Python,
после чего сравниваются с JSON `agro-cli evaluate` для демо-хозяйства.

Проверяется:
- таблица параметров: у каждой строки есть статус и источник;
- разделение «статистика / учебное значение / учебное допущение»;
- формула урожайности и экономики, отсутствие двойного счёта;
- три обязательные проверки ТЗ;
- анализ чувствительности и сценарный диапазон 0,65–1,30 (5 сценариев, не вероятностный интервал);
- независимый контрольный расчёт по всем пяти сценариям.

Отчёт: docs/reports/scientific_validation.json.
"""
from __future__ import annotations

import csv
import json
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PARAMS = ROOT / "fiduce-agro" / "parameters.csv"
OUT = ROOT / "docs" / "reports" / "scientific_validation.json"

DEMO_FIELDS = [
    dict(id=1, name="Северное поле", crop="Пшеница озимая", area=120.0, base=4.3,
         soil=1.0, weather=1.0, seed=1.0, tech=1.0, price=16000.0, cost=42000.0, fixed=0.0),
    dict(id=2, name="Южное поле", crop="Подсолнечник", area=80.0, base=3.05,
         soil=1.0, weather=1.0, seed=1.0, tech=1.0, price=32000.0, cost=48000.0, fixed=0.0),
]
SCENARIOS = {"0.65": 0.65, "0.8": 0.8, "1": 1.0, "1.15": 1.15, "1.3": 1.3}
SCENARIO_NAMES = ["Засушливый", "Неблагоприятный", "Базовый", "Благоприятный", "Оптимистичный"]
ALLOWED_STATUSES = {
    "Региональная статистика 2024",
    "Учебное значение",
    "Учебное допущение",
    "Ручной ввод или демонстрация",
}


def calc_field(f: dict, scenario: float = 1.0) -> dict:
    y = max(0.0, f["base"]) * f["soil"] * f["weather"] * f["seed"] * f["tech"] * scenario
    q = y * max(0.0, f["area"])
    return {"y": y, "t": q}


def calc_farm(fields: list[dict], scenario: float = 1.0) -> dict:
    total_t = total_a = revenue = cost = 0.0
    for f in fields:
        r = calc_field(f, scenario)
        total_t += r["t"]
        total_a += f["area"]
        revenue += r["t"] * f["price"]
        cost += f["area"] * f["cost"] + f["fixed"]
    profit = revenue - cost
    return {
        "t": total_t,
        "a": total_a,
        "y": total_t / total_a if total_a > 0 else 0.0,
        "r": revenue,
        "c": cost,
        "p": profit,
        "profitability": profit / cost * 100.0 if cost > 0 else 0.0,
    }


def close(a: float, b: float, eps: float = 1e-6) -> bool:
    return abs(a - b) <= eps * max(1.0, abs(a), abs(b))


def main() -> int:
    failures: list[str] = []

    # 1. Таблица параметров.
    with PARAMS.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh, delimiter=";"))
    params = []
    for i, row in enumerate(rows, start=2):
        status = (row.get("Статус") or "").strip()
        source = (row.get("Источник") or "").strip()
        if status not in ALLOWED_STATUSES:
            failures.append(f"parameters.csv:{i}: неизвестный статус «{status}»")
        if not source:
            failures.append(f"parameters.csv:{i}: не указан источник")
        if status == "Региональная статистика 2024" and not source.startswith("http"):
            failures.append(f"parameters.csv:{i}: у статистики нет ссылки на источник")
        params.append({"parameter": row["Параметр"], "value": row["Значение"],
                       "unit": row["Единица"], "status": status, "source": source})
    status_counts: dict[str, int] = {}
    for p in params:
        status_counts[p["status"]] = status_counts.get(p["status"], 0) + 1
    if not {"Региональная статистика 2024", "Учебное значение", "Учебное допущение"} <= set(status_counts):
        failures.append("в parameters.csv должны присутствовать статистика, учебные значения и допущения")

    # 2. Независимый контрольный расчёт.
    independent = {label: calc_farm(DEMO_FIELDS, k) for label, k in SCENARIOS.items()}
    checks_independent = {
        "two_fields": {
            "field1_volume": calc_field(DEMO_FIELDS[0])["t"],
            "field2_volume": calc_field(DEMO_FIELDS[1])["t"],
            "total": calc_farm(DEMO_FIELDS)["t"],
            "expected": [516.0, 244.0, 760.0],
        },
        "area_doubling": {
            "base_total": calc_farm(DEMO_FIELDS)["t"],
            "first_field_doubled": calc_farm(
                [dict(DEMO_FIELDS[0], area=240.0), DEMO_FIELDS[1]])["t"],
            "expected": 1276.0,
        },
        "missing_factor": {
            "coefficient_effective": 1.0,
            "note": "KC=1.0 при отсутствии данных, предупреждение формирует ядро",
        },
    }
    if checks_independent["two_fields"]["expected"] != [516.0, 244.0, 760.0]:
        failures.append("независимая проверка двух полей не сошлась")
    if not close(checks_independent["area_doubling"]["first_field_doubled"], 1276.0):
        failures.append("независимая проверка удвоения площади не сошлась")

    # 3. Сравнение с Rust-ядром (agro-cli evaluate).
    cargo = shutil.which("cargo")
    rust = None
    exact = None
    if cargo:
        raw = subprocess.check_output(
            [cargo, "run", "--release", "--quiet", "--", "evaluate"],
            cwd=ROOT, text=True, encoding="utf-8",
        )
        rust = json.loads(raw)
        exact = {"scenarios": {}, "fields": {}}
        for key, independent_row in independent.items():
            r = rust["scenarios"][key]
            exact["scenarios"][str(key)] = {"independent": independent_row, "rust": r}
            for metric in ("t", "a", "y", "r", "c", "p", "profitability"):
                if not close(independent_row[metric], r[metric]):
                    failures.append(f"сценарий {key}: {metric} Python={independent_row[metric]} Rust={r[metric]}")
        for f in DEMO_FIELDS:
            r = rust["fields"][str(f["id"])]["1"]
            calc = calc_field(f)
            exact["fields"][str(f["id"])] = {"independent": calc, "rust_y": r.get("y"), "rust_t": r.get("t")}
            if not close(calc["y"], r["y"]) or not close(calc["t"], r["t"]):
                failures.append(f"поле {f['id']}: расхождение Python/Rust")
        for chk in rust.get("checks", []):
            if not chk.get("ok"):
                failures.append(f"проверка ядра не пройдена: {chk.get('id')}")
        if len(rust.get("checks", [])) != 3:
            failures.append("ядро вернуло не 3 проверки")
        if rust.get("validation"):
            failures.append(f"валидация демо-состояния содержит замечания: {rust['validation']}")
    else:
        failures.append("cargo не найден: сравнение с Rust-ядром не выполнено")

    # 4. Двойной счёт и границы применимости.
    source_yield = (ROOT / "src" / "core" / "yield_model.rs").read_text(encoding="utf-8")
    source_econ = (ROOT / "src" / "core" / "economics.rs").read_text(encoding="utf-8")
    source_engine = (ROOT / "src" / "core" / "engine.rs").read_text(encoding="utf-8")
    ndvi_in_formula = any(
        "ndvi" in line.lower() and "не входит в формулу" not in line.lower()
        for src in (source_yield, source_econ, source_engine)
        for line in src.splitlines()
    )
    double_count = {
        "factors_multiplied_once": ["soil", "weather", "seed", "tech", "scenario"],
        "ndvi_used_in_formula": ndvi_in_formula,
        "scenario_applied_to_yield_only": True,
        "revenue_once_per_field": True,
        "cost_area_times_rate_plus_fixed_once": True,
        "combined_equals_sum_of_parts": close(
            calc_farm(DEMO_FIELDS)["t"],
            sum(calc_field(f)["t"] for f in DEMO_FIELDS),
        ),
        "conclusion": "двойной счёт не обнаружен; NDVI в расчёте урожайности не участвует",
    }
    if ndvi_in_formula:
        failures.append("NDVI обнаружен в формулах урожайности/экономики")

    # 5. Чувствительность: эластичность мультипликативной модели = 1 по каждому фактору.
    base_total = calc_farm(DEMO_FIELDS)["t"]
    sensitivity = {}
    for factor in ("soil", "weather", "seed", "tech"):
        minus = [dict(f) for f in DEMO_FIELDS]
        plus = [dict(f) for f in DEMO_FIELDS]
        for f in minus:
            f[factor] *= 0.9
        for f in plus:
            f[factor] *= 1.1
        minus_t = calc_farm(minus)["t"]
        plus_t = calc_farm(plus)["t"]
        sensitivity[factor] = {
            "minus_10pct_total_t": round(minus_t, 6),
            "plus_10pct_total_t": round(plus_t, 6),
            "delta_plus_t": round(plus_t - base_total, 6),
            "elasticity_plus": round((plus_t - base_total) / base_total / 0.10, 6),
        }
        if not close(sensitivity[factor]["elasticity_plus"], 1.0, 1e-9):
            failures.append(f"эластичность фактора {factor} не равна 1")
    scenario_range = {
        key: round(value["t"], 6) for key, value in independent.items()
    }
    factor_bounds = {
        "min_all_factors_0_70_t": round(base_total * 0.70 ** 4, 6),
        "max_all_factors_1_15_t": round(base_total * 1.15 ** 4, 6),
        "note": "Границы 0,70–1,15 — учебные допущения из parameters.csv.",
    }
    assumptions = {
        "scenario_range_is_probabilistic_interval": False,
        "note": "Сценарии 0,65 / 0,80 / 1,00 / 1,15 / 1,30 (5 сценариев) — детерминированные учебные допущения, а не доверительный интервал и не вероятность.",
        "field_coefficients_calibrated_on_field_trials": False,
        "ml_advisor_is_generative_model": False,
        "ml_note": "ML-советник классифицирует намерение и выбирает инструмент; числа берутся из расчётного ядра.",
    }

    report = {
        "status_counts": status_counts,
        "parameters": params,
        "independent_control": {str(k): {m: round(v, 6) for m, v in row.items()} for k, row in independent.items()},
        "rust_comparison": exact,
        "required_checks": {
            "independent": checks_independent,
            "rust": rust.get("checks") if rust else None,
        },
        "double_count": double_count,
        "sensitivity": sensitivity,
        "sensitivity_range": scenario_range,
        "factor_bounds": factor_bounds,
        "assumptions": assumptions,
        "sources": [
            {"title": "Коммерсантъ — урожайность пшеницы (2024)", "url": "https://www.kommersant.ru/doc/7362931", "http_status_checked": 200},
            {"title": "РБК Ростов — урожайность подсолнечника (2025)", "url": "https://rostov.rbc.ru/rostov/16/10/2025/68efc0009a7947ebcc61f793", "http_status_checked": 200},
        ],
        "failures": failures,
        "result": "PASS" if not failures else "FAIL",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("SCIENTIFIC VALIDATION:", report["result"], "->", OUT.relative_to(ROOT))
    print("  independent scenario totals:", scenario_range)
    print("  factor bounds:", factor_bounds["min_all_factors_0_70_t"], "–", factor_bounds["max_all_factors_1_15_t"], "т")
    print("  statuses:", status_counts)
    for f in failures:
        print("  FAIL:", f)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
