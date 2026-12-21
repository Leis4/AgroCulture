"""Независимая оценка ML-советника Fiduce Agro v2 на holdout.

Читает fiduce-agro/model.json и ml/evaluation/holdout.json (120 естественных
фраз, 15 на класс, не участвовавших в обучении и генерации), повторяет
инференс так же, как Rust-ядро: FNV-1a хеширование признаков, idf,
L2-нормировка, логистическая регрессия, температура, порог unknown.

Отчёт: ml/evaluation/latest_report.json + краткий вывод в консоль.
"""
from __future__ import annotations

import json
import math
import pathlib
import re
import statistics
import sys
import time

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml"))
from normalization import normalize_text, normalize_tokens  # noqa: E402

MODEL = ROOT / "fiduce-agro" / "model.json"
HOLDOUT = ROOT / "ml" / "evaluation" / "holdout.json"
TRAIN = ROOT / "ml" / "datasets" / "advisor_intents_ru.json"
OUT = ROOT / "ml" / "evaluation" / "latest_report.json"
TOKEN_RE = re.compile(r"[а-яa-z0-9]+")


def fnv1a32(feature: str) -> int:
    h = 2166136261
    for byte in feature.encode("utf-8"):
        h ^= byte
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def features(text: str) -> list[str]:
    out: list[str] = []
    for word in normalize_tokens(TOKEN_RE.findall(normalize_text(text))):
        out.append("w:" + word)
        padded = " " + word + " "
        for i in range(len(padded) - 2):
            out.append("c:" + padded[i : i + 3])
    return out


class Model:
    def __init__(self, path: pathlib.Path):
        self.raw = json.loads(path.read_text(encoding="utf-8"))
        self.classes: list[str] = self.raw["classes"]
        self.dim: int = self.raw["dim"]
        self.idf = np.asarray(self.raw["idf"], dtype=np.float64)
        self.coef = np.asarray(self.raw["coef"], dtype=np.float64)
        self.intercept = np.asarray(self.raw["intercept"], dtype=np.float64)
        self.temperature = float(self.raw["temperature"])
        self.threshold = float(self.raw["threshold"])
        self.unknown_idx = self.classes.index("unknown")

    def probabilities(self, text: str) -> tuple[np.ndarray, dict[int, int]]:
        counts: dict[int, int] = {}
        for feature in features(text):
            idx = fnv1a32(feature) % self.dim
            counts[idx] = counts.get(idx, 0) + 1
        x = np.zeros(self.dim, dtype=np.float64)
        for idx, count in counts.items():
            x[idx] = (1.0 + math.log(count)) * self.idf[idx]
        norm = float(np.linalg.norm(x))
        if norm > 0:
            x /= norm
        logits = (self.coef @ x + self.intercept) / self.temperature
        logits -= logits.max()
        exp = np.exp(logits)
        return exp / exp.sum(), counts

    def predict(self, text: str) -> tuple[str, float, int, int]:
        probs, _ = self.probabilities(text)
        top_idx = int(np.argmax(probs))
        confidence = float(probs[top_idx])
        intent = self.classes[self.unknown_idx] if confidence < self.threshold else self.classes[top_idx]
        return intent, confidence, top_idx, int(np.argmax(probs))


def main() -> None:
    model = Model(MODEL)
    holdout = json.loads(HOLDOUT.read_text(encoding="utf-8"))
    train = json.loads(TRAIN.read_text(encoding="utf-8"))
    classes = model.classes

    confusion = {a: {b: 0 for b in classes} for a in classes}
    errors = []
    latencies = []
    confidences = []
    correctness = []
    total = correct = 0

    for expected in classes:
        for query in holdout.get(expected, []):
            started = time.perf_counter()
            got, conf, top_idx, _ = model.predict(query)
            latencies.append((time.perf_counter() - started) * 1000.0)
            total += 1
            correct += int(got == expected)
            confusion[expected][got] += 1
            confidences.append(conf)
            correctness.append(int(got == expected))
            if got != expected:
                errors.append({
                    "expected": expected,
                    "got": got,
                    "top_class": classes[top_idx],
                    "confidence": round(conf, 4),
                    "query": query,
                })

    per_class = {}
    for cls in classes:
        tp = confusion[cls][cls]
        support = sum(confusion[cls].values())
        predicted = sum(confusion[actual][cls] for actual in classes)
        precision = tp / predicted if predicted else 0.0
        recall = tp / support if support else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[cls] = {
            "support": support,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
        }
    macro_f1 = round(statistics.mean(v["f1"] for v in per_class.values()), 4)

    # Ожидаемая калибровка (ECE, 10 корзин) по top-1 уверенности модели.
    ece = 0.0
    bins = []
    conf_arr = np.asarray(confidences)
    corr_arr = np.asarray(correctness, dtype=np.float64)
    for i in range(10):
        lo, hi = i / 10.0, (i + 1) / 10.0
        mask = (conf_arr >= lo) & (conf_arr < hi if i < 9 else conf_arr <= hi)
        if mask.any():
            bin_conf = float(conf_arr[mask].mean())
            bin_acc = float(corr_arr[mask].mean())
            ece += float(mask.mean()) * abs(bin_acc - bin_conf)
            bins.append({"range": [round(lo, 1), round(hi, 1)], "count": int(mask.sum()),
                         "confidence": round(bin_conf, 4), "accuracy": round(bin_acc, 4)})

    train_total = sum(len(v) for v in train.values())
    result = {
        "model_version": model.raw["version"],
        "algorithm": model.raw["algorithm"],
        "model_bytes": MODEL.stat().st_size,
        "train_samples": train_total,
        "samples_in_model": model.raw["samples"],
        "holdout_total": total,
        "correct": correct,
        "accuracy_percent": round(100.0 * correct / total, 2) if total else 0.0,
        "macro_f1": macro_f1,
        "unknown_recall": per_class["unknown"]["recall"],
        "threshold": model.threshold,
        "temperature": model.temperature,
        "calibration_oof": model.raw["calibration"],
        "ece_10bin": round(ece, 4),
        "calibration_bins": bins,
        "per_class": per_class,
        "confusion_matrix": confusion,
        "errors": errors,
        "latency_ms": {
            "mean": round(statistics.mean(latencies), 4),
            "p95": round(sorted(latencies)[int(0.95 * (len(latencies) - 1))], 4),
        },
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"samples: train={train_total}, holdout={total}, model={result['model_bytes']} bytes")
    print(f"holdout accuracy: {correct}/{total} = {result['accuracy_percent']}%, macro-F1={macro_f1}")
    print(f"unknown recall: {result['unknown_recall']:.4f}; ECE(10)={result['ece_10bin']:.4f}; "
          f"latency mean={result['latency_ms']['mean']} ms, p95={result['latency_ms']['p95']} ms")
    for cls in classes:
        row = per_class[cls]
        print(f"  {cls:8s} P={row['precision']:.2f} R={row['recall']:.2f} F1={row['f1']:.2f} n={row['support']}")
    print(f"errors: {len(errors)}")
    for err in errors:
        print(f"  {err['expected']} -> {err['got']} (top {err['top_class']} {err['confidence']}): {err['query']}")


if __name__ == "__main__":
    main()
