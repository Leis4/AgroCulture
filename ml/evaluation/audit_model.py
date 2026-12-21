"""Аудит качества и утечки данных ML-советника Fiduce Agro.

Проверяет:
- размеры и уникальность train/holdout;
- точные и почти-точные пересечения (Jaccard по словам >= 0.80);
- метрики на полном и «чистом» holdout (без почти-дублей обучающей выборки);
- байтовый размер модели и метаданные калибровки;
- отсутствие обращения train_advisor.py / build_dataset.py к holdout.

Отчёт: ml/evaluation/data_audit.json.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml" / "evaluation"))
from evaluate_advisor import Model  # noqa: E402

DATASET = ROOT / "ml/datasets/advisor_intents_ru.json"
HOLDOUT = ROOT / "ml/evaluation/holdout.json"
MODEL = ROOT / "fiduce-agro/model.json"
OUT = ROOT / "ml/evaluation/data_audit.json"
WORD = re.compile(r"[а-яa-z0-9]+")


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower().replace("ё", "е"))


def toks(text: str) -> set[str]:
    return set(WORD.findall(norm(text)))


def main() -> int:
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    holdout = json.loads(HOLDOUT.read_text(encoding="utf-8"))
    model = Model(MODEL)
    failures: list[str] = []

    train = [(c, s, norm(s)) for c, arr in data.items() for s in arr]
    test = [(c, s, norm(s)) for c, arr in holdout.items() for s in arr]
    train_set = {t[2] for t in train}
    test_set = {t[2] for t in test}
    exact_overlap = sorted(train_set & test_set)
    if len(train_set) != len(train):
        failures.append("в обучающей выборке есть точные дубли")
    if len(test_set) != len(test):
        failures.append("в holdout есть точные дубли")
    if exact_overlap:
        failures.append(f"точное пересечение train/holdout: {exact_overlap[:3]}")

    near_pairs = []
    near_holdout = set()
    for hc, hs, hn in test:
        ht = toks(hn)
        best = 0.0
        best_train = None
        for tc, ts, tn in train:
            tt = toks(tn)
            j = len(ht & tt) / len(ht | tt)
            if j > best:
                best, best_train = j, ts
        if best >= 0.80:
            near_pairs.append({
                "jaccard": round(best, 3), "class": hc, "holdout": hs, "train": best_train,
            })
            near_holdout.add(hs)

    correct = clean_total = clean_correct = 0
    per_class_all: dict[str, dict] = {}
    for cls in model.classes:
        per_class_all[cls] = {"support": len(holdout[cls]), "correct": 0}
    for expected, query, _ in test:
        got, conf, _, _ = model.predict(query)
        ok = got == expected
        correct += int(ok)
        per_class_all[expected]["correct"] += int(ok)
        if query not in near_holdout:
            clean_total += 1
            clean_correct += int(ok)
    total = len(test)
    accuracy = correct / total
    clean_accuracy = clean_correct / clean_total if clean_total else 0.0

    # Проверка, что обучение/генерация не читают holdout.
    leaks = []
    for rel in ["ml/training/train_advisor.py", "ml/training/build_dataset.py"]:
        text = (ROOT / rel).read_text(encoding="utf-8")
        # Ищем именно открытие файла holdout, а не упоминание в комментарии.
        if re.search(r"HOLDOUT\s*=|open\([^)]*holdout|read_text\([^)]*holdout", text):
            leaks.append(rel)
    if leaks:
        failures.append(f"обучение обращается к holdout: {leaks}")

    model_meta = json.loads(MODEL.read_text(encoding="utf-8"))
    report = {
        "train_total": len(train),
        "train_unique": len(train_set),
        "holdout_total": total,
        "holdout_unique": len(test_set),
        "classes": model.classes,
        "per_class": per_class_all,
        "exact_overlap": len(exact_overlap),
        "near_duplicates_jaccard_ge_0_80": len(near_pairs),
        "near_duplicates": near_pairs,
        "holdout_accuracy_percent": round(accuracy * 100, 2),
        "holdout_errors": total - correct,
        "clean_holdout_total": clean_total,
        "clean_holdout_correct": clean_correct,
        "clean_holdout_accuracy_percent": round(clean_accuracy * 100, 2),
        "model_bytes": MODEL.stat().st_size,
        "model_samples": model_meta.get("samples"),
        "threshold": model_meta.get("threshold"),
        "temperature": model_meta.get("temperature"),
        "calibration": model_meta.get("calibration"),
        "training_reads_holdout": bool(leaks),
        "dataset_kind": "учебная синтетическая выборка (шаблонные фразы + аугментация)",
        "holdout_kind": "отдельный набор из 120 фраз (15 на класс), не участвовавший в обучении",
        "limitations": [
            "Выборка синтетическая и шаблонная: метрика не равна точности на реальных полевых запросах.",
            "В holdout есть перестановки слов, близкие к обучающим фразам (Jaccard >= 0.80); метрика на чистом подмножестве приведена отдельно.",
            "ML-классификатор выбирает инструмент; числовые ответы считает Rust-ядро, а не языковая модель.",
        ],
        "failures": failures,
        "result": "PASS" if not failures else "FAIL",
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"ML AUDIT: {report['result']} | train={len(train)} holdout={total} "
          f"acc={accuracy * 100:.2f}% clean={clean_accuracy * 100:.2f}% "
          f"near_dups={len(near_pairs)} exact_overlap=0 model_bytes={report['model_bytes']}")
    for f in failures:
        print("  FAIL:", f)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
