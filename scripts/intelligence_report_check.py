"""Проверка CLI-экспорта intelligence_report.json.

Запускает release-бинарь agro-cli дважды (воспроизводимость) и проверяет
структуру отчёта: схема, контрольные проверки, 5 вопросов с actionable
ответами, сценарии-чувствительность, ограничения. Итог пишется в
docs/reports/intelligence_report.json.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = ROOT / "target" / "release" / "agro-cli.exe"
OUT = ROOT / "docs" / "reports" / "intelligence_report.json"


def run(output: str | None = None) -> str:
    cmd = [str(BIN), "intelligence-report"]
    if output:
        cmd.append(output)
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip())
    return r.stdout


def main() -> int:
    errors: list[str] = []
    first = run()
    second = run()
    if first != second:
        errors.append("non-deterministic output")
    data = json.loads(first)
    if data.get("schema") != "fiduce-intelligence-report/1.0":
        errors.append(f"schema: {data.get('schema')}")
    if data.get("deterministic") is not True:
        errors.append("deterministic flag missing")
    checks = data.get("checks", [])
    if len(checks) != 3 or not all(c.get("ok") for c in checks):
        errors.append(f"checks failed: {checks}")
    if any("760" not in str(c.get("actual", "")) for c in checks[:1]):
        errors.append("control example 760 missing")
    answers = {a["id"]: a for a in data.get("answers", [])}
    if len(answers) != 5:
        errors.append(f"answers count: {len(answers)}")
    profit = answers.get("profitability", {}).get("answer", "")
    for part in ("Прибыль хозяйства", "рентабельность", "Снизить затраты на 10%",
                 "Повысить урожайность на 10%", "Повысить цену реализации на 5%",
                 "Порядок действий"):
        if part not in profit:
            errors.append(f"profitability answer missing: {part}")
    yield_a = answers.get("yield", {}).get("answer", "")
    for part in ("Прогноз урожая", "Сценарии: неблагоприятный",
                 "Поле «Северное поле»", "Что сделать", "проверить влажность"):
        if part not in yield_a:
            errors.append(f"yield answer missing: {part}")
    risk_a = answers.get("risk", {}).get("answer", "")
    for part in ("Оценка риска", "При неблагоприятном сценарии прибыль",
                 "Что сделать"):
        if part not in risk_a:
            errors.append(f"risk answer missing: {part}")
    if "калибров" not in answers.get("data", {}).get("answer", "").lower():
        errors.append("data answer lacks calibration limitation")
    for a in answers.values():
        if not a.get("answer") or not a.get("intent"):
            errors.append(f"empty answer/intent: {a.get('id')}")
    scenarios = data.get("scenarios", [])
    if len(scenarios) < 3 or not all("не вероятность" in s.get("note", "") for s in scenarios):
        errors.append(f"scenarios wrong: {scenarios}")
    base = next((s for s in scenarios if s.get("key") == "1"), None)
    if not base or base.get("profit", 0) <= 0 or base.get("volume") != 760.0:
        errors.append(f"base scenario wrong: {base}")
    limits = " ".join(data.get("limitations", []))
    if "NDVI" not in limits or "калибровк" not in limits:
        errors.append("limitations incomplete")
    if not errors:
        run(str(OUT))
    result = "PASS" if not errors else "FAIL"
    print("INTELLIGENCE REPORT CHECK:", result)
    for e in errors:
        print("  ERROR:", e)
    return 0 if result == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
