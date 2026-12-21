"""Оценка локального советника Fiduce Agro на независимом аудиторском наборе.

Набор `ml/evaluation/independent_test_ru.json` составлен вручную отдельно от
обучающих шаблонов и holdout. Скрипт вызывает Rust-ядро (`agro-cli eval-json`),
поэтому проверяет реальное поведение советника (инструменты, задачи, сроки,
уточнения), а не только argmax классификатора.

Метрики:
- доля полностью пройденных кейсов (все ожидания кейса) и по категориям;
- точность классификатора до порога unknown и итогового намерения (по кейсам с меткой class);
- ложные срабатывания на классе unknown (ответ без уточнения);
- уверенность: средняя у верных/ошибочных, ECE (10 бинов), доля ниже порога;
- список всех несоответствий с фактическими ответами.

Отчёт: ml/evaluation/independent_report.json. Запуск:
    python ml/evaluation/evaluate_independent.py
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
TEST_SET = ROOT / "ml/evaluation/independent_test_ru.json"
OUT = ROOT / "ml/evaluation/independent_report.json"
FIELD_NAMES = {"1": "Северное поле", "2": "Южное поле"}


def run_advisor(cases: list[dict]) -> list[dict]:
    cargo = shutil.which("cargo")
    if not cargo:
        raise SystemExit("cargo не найден: нужен Rust-инструментарий")
    payload = [
        {"query": c["query"], "now_ms": c.get("now_ms")}
        for c in cases
    ]
    payload = [{k: v for k, v in row.items() if v is not None} for row in payload]
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as tmp:
        json.dump(payload, tmp, ensure_ascii=False)
        tmp_path = pathlib.Path(tmp.name)
    try:
        raw = subprocess.check_output(
            [cargo, "run", "--release", "--quiet", "--", "eval-json", str(tmp_path)],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
        )
    finally:
        tmp_path.unlink(missing_ok=True)
    return json.loads(raw)


def check_case(case: dict, reply: dict) -> list[str]:
    errors: list[str] = []
    exp = case.get("expect", {})
    if "intent" in exp and reply["intent"] != exp["intent"]:
        errors.append(f"intent: ожидалось {exp['intent']!r}, получено {reply['intent']!r}")
    if "tool" in exp and reply["tool"] != exp["tool"]:
        errors.append(f"tool: ожидалось {exp['tool']!r}, получено {reply['tool']!r}")
    if "clarification" in exp and reply["clarification"] != exp["clarification"]:
        errors.append(f"clarification: ожидалось {exp['clarification']}, получено {reply['clarification']}")
    if "task_added" in exp and reply["task_added"] != exp["task_added"]:
        errors.append(f"task_added: ожидалось {exp['task_added']}, получено {reply['task_added']}")
    # Форматирование чисел в ядре использует неразрывный пробел между
    # разрядами; для проверки наличия числа сравниваем с обычным пробелом.
    answer_plain = reply["answer"].replace("\u00a0", " ").replace("\u202f", " ")
    for needle in exp.get("answer_contains", []):
        if needle.replace("\u00a0", " ") not in answer_plain:
            errors.append(f"answer не содержит {needle!r}")
    # Последняя задача в списке — только что добавленная (демо-задачи имеют id 1..3).
    added = None
    if reply["task_added"]:
        added = reply["tasks"][-1] if reply["tasks"] else None
        if added is None:
            errors.append("task_added=true, но задачи нет")
    if "due" in exp:
        got = added.get("due") if added else None
        if got != exp["due"]:
            errors.append(f"due: ожидалось {exp['due']!r}, получено {got!r}")
    if "priority" in exp:
        got = added.get("priority") if added else None
        if got != exp["priority"]:
            errors.append(f"priority: ожидалось {exp['priority']!r}, получено {got!r}")
    if "field" in exp:
        got = FIELD_NAMES.get(str(added.get("field_id"))) if added else None
        if got != exp["field"]:
            errors.append(f"field: ожидалось {exp['field']!r}, получено {got!r}")
    if "task_text_contains" in exp:
        text = added.get("text", "") if added else ""
        for needle in exp["task_text_contains"]:
            if needle not in text:
                errors.append(f"task.text не содержит {needle!r}: {text!r}")
    return errors


def ece_10bin(pairs: list[tuple[float, int]]) -> float:
    if not pairs:
        return 0.0
    total = len(pairs)
    ece = 0.0
    for b in range(10):
        lo, hi = b / 10, (b + 1) / 10
        bucket = [(p, y) for p, y in pairs if (lo < p <= hi) or (b == 0 and p == 0)]
        if not bucket:
            continue
        acc = sum(y for _, y in bucket) / len(bucket)
        conf = sum(p for p, _ in bucket) / len(bucket)
        ece += len(bucket) / total * abs(acc - conf)
    return round(ece, 4)


def main() -> int:
    data = json.loads(TEST_SET.read_text(encoding="utf-8"))
    cases = data["cases"]
    replies = run_advisor(cases)
    if len(replies) != len(cases):
        raise SystemExit(f"ядро вернуло {len(replies)} ответов на {len(cases)} кейсов")

    per_category: dict[str, dict] = {}
    failures = []
    checked_cases = 0
    passed_cases = 0
    for case, reply in zip(cases, replies):
        errors = check_case(case, reply)
        cat = case["category"]
        row = per_category.setdefault(cat, {"total": 0, "passed": 0, "failures": []})
        row["total"] += 1
        checked_cases += 1
        if errors:
            row["failures"].append({"id": case["id"], "query": case["query"], "errors": errors})
            failures.append({
                "id": case["id"], "category": cat, "query": case["query"],
                "expected": case.get("expect", {}), "errors": errors,
                "reply": {
                    "intent": reply["intent"], "tool": reply["tool"],
                    "task_added": reply["task_added"], "clarification": reply["clarification"],
                    "answer": reply["answer"],
                    "classification": reply.get("classification"),
                },
            })
        else:
            row["passed"] += 1
            passed_cases += 1

    # Метрики классификатора на кейсах с явной меткой class (до/после порога).
    labeled = [(c, r) for c, r in zip(cases, replies) if c.get("class")]
    raw_correct = 0
    eff_correct = 0
    conf_pairs: list[tuple[float, int]] = []
    conf_correct: list[float] = []
    conf_wrong: list[float] = []
    thresholded = 0
    per_class: dict[str, dict] = {}
    unknown_total = unknown_fp = 0
    for case, reply in labeled:
        gold = case["class"]
        cls = reply.get("classification") or {}
        top = cls.get("top_intent")
        raw_ok = top == gold
        eff_ok = reply["intent"] == gold
        raw_correct += int(raw_ok)
        eff_correct += int(eff_ok)
        conf = float(cls.get("confidence") or 0.0)
        conf_pairs.append((conf, int(eff_ok)))
        (conf_correct if eff_ok else conf_wrong).append(conf)
        if cls.get("thresholded"):
            thresholded += 1
        row = per_class.setdefault(gold, {"support": 0, "raw_correct": 0, "effective_correct": 0, "wrong": []})
        row["support"] += 1
        row["raw_correct"] += int(raw_ok)
        row["effective_correct"] += int(eff_ok)
        if not eff_ok:
            row["wrong"].append({"id": case["id"], "query": case["query"], "intent": reply["intent"], "tool": reply["tool"]})
        if gold == "unknown":
            unknown_total += 1
            # Ложное срабатывание: система не распознала неопределённость и не задала вопрос.
            if not reply["clarification"]:
                unknown_fp += 1

    rows = []
    for case, reply, errs in zip(cases, replies, []):
        pass
    searchable = [
        {"id": c["id"], "query": c["query"], "intent": r["intent"], "tool": r["tool"], "passed": check_case(c, r) == []}
        for c, r in zip(cases, replies)
    ]

    report = {
        "test_set": str(TEST_SET.relative_to(ROOT)).replace("\\", "/"),
        "total_cases": len(cases),
        "passed_cases": passed_cases,
        "pass_rate_percent": round(passed_cases / len(cases) * 100, 2),
        "per_category": {
            k: {
                "total": v["total"],
                "passed": v["passed"],
                "pass_rate_percent": round(v["passed"] / v["total"] * 100, 2),
            }
            for k, v in per_category.items()
        },
        "classifier": {
            "labeled_cases": len(labeled),
            "raw_argmax_accuracy_percent": round(raw_correct / len(labeled) * 100, 2) if labeled else 0.0,
            "effective_intent_accuracy_percent": round(eff_correct / len(labeled) * 100, 2) if labeled else 0.0,
            "thresholded_count": thresholded,
            "per_class": per_class,
            "confidence": {
                "mean_correct": round(sum(conf_correct) / len(conf_correct), 4) if conf_correct else None,
                "mean_wrong": round(sum(conf_wrong) / len(conf_wrong), 4) if conf_wrong else None,
                "min": round(min((p for p, _ in conf_pairs), default=0.0), 4),
                "ece_10bin": ece_10bin(conf_pairs),
            },
            "unknown": {
                "total": unknown_total,
                "false_positives": unknown_fp,
                "false_positive_rate_percent": round(unknown_fp / unknown_total * 100, 2) if unknown_total else 0.0,
            },
        },
        "failures": failures,
        "cases": searchable,
        "note": (
            "Аудиторский набор отдельный от train/holdout; модель не переобучалась. "
            "Метрика эффективного намерения учитывает инструменты советника (compare/risks/explain и т.п.), "
            "поэтому для кейсов с tool допустимо расхождение с меткой class."
        ),
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"INDEPENDENT ADVISOR AUDIT: {passed_cases}/{len(cases)} = {report['pass_rate_percent']}%")
    for k, v in report["per_category"].items():
        print(f"  {k:18s} {v['passed']:3d}/{v['total']:3d} = {v['pass_rate_percent']}%")
    cl = report["classifier"]
    print(
        f"classifier: raw={cl['raw_argmax_accuracy_percent']}% effective={cl['effective_intent_accuracy_percent']}% "
        f"thresholded={cl['thresholded_count']} ECE={cl['confidence']['ece_10bin']} "
        f"unknown_FP={cl['unknown']['false_positives']}/{cl['unknown']['total']}"
    )
    for f in failures:
        print(f"  FAIL {f['id']} [{f['category']}] {f['query']!r}: {'; '.join(f['errors'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
