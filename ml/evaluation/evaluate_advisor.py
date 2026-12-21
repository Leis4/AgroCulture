"""Независимая оценка качества классификатора намерений.

Загружает fiduce-agro/model.json и ml/evaluation/holdout.json (фразы,
не входившие в обучение), повторяет инференс ядра и печатает accuracy,
матрицу ошибок и скорость. Код не импортирует train.py.
"""
import json
import math
import pathlib
import re
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
MODEL = json.loads((ROOT / "fiduce-agro" / "model.json").read_text(encoding="utf-8"))
HOLDOUT = ROOT / "ml" / "evaluation" / "holdout.json"
TOKEN_RE = re.compile(r"[а-яa-z0-9]+")
MARGIN = 0.15


def tokenize(text: str):
    return TOKEN_RE.findall(text.lower().replace("ё", "е"))


def classify(question: str, model=MODEL):
    known = [w for w in tokenize(question) if w in set(model["vocab"])]
    if not known:
        return "unknown"
    v = len(model["vocab"])
    scores = []
    for k, c in model["classes"].items():
        s = sum(math.log(((c["counts"].get(w, 0) + 1) / (c["total"] + v))) for w in known)
        scores.append((s, k))
    scores.sort(key=lambda x: (-x[0], x[1]))
    margin = scores[0][0] - scores[1][0]
    return "unknown" if margin < MARGIN else scores[0][1]


def main():
    data = json.loads(HOLDOUT.read_text(encoding="utf-8"))
    total = correct = 0
    per_class = {}
    errors = []
    latencies = []
    for expected, questions in data.items():
        ok = 0
        for q in questions:
            t0 = time.perf_counter()
            got = classify(q)
            latencies.append((time.perf_counter() - t0) * 1000.0)
            total += 1
            if got == expected:
                correct += 1
                ok += 1
            else:
                errors.append((expected, got, q))
        per_class[expected] = (ok, len(questions))
    acc = correct / total * 100.0
    lat_sorted = sorted(latencies)
    p95 = lat_sorted[int(len(lat_sorted) * 0.95) - 1] if lat_sorted else 0.0
    result = {
        "samples_in_model": MODEL["samples"],
        "vocab_size": len(MODEL["vocab"]),
        "holdout_total": total,
        "correct": correct,
        "accuracy_percent": round(acc, 2),
        "per_class": {k: {"correct": v[0], "total": v[1]} for k, v in per_class.items()},
        "errors": [{"expected": e, "got": g, "query": q} for e, g, q in errors],
        "latency_ms": {"mean": round(sum(latencies) / len(latencies), 4), "p95": round(p95, 4)},
    }
    out = ROOT / "ml" / "evaluation" / "latest_report.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
