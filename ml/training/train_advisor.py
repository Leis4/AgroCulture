"""Обучение компактного классификатора намерений (Multinomial Naive Bayes).

Читает ml/datasets/advisor_intents_ru.json, пишет fiduce-agro/model.json
в формате, совместимом с прототипом и Rust-ядром (src/core/ml.rs).
Зависимостей нет — только стандартная библиотека.
"""
import collections
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATASET = ROOT / "ml" / "datasets" / "advisor_intents_ru.json"
OUT = ROOT / "fiduce-agro" / "model.json"

TOKEN_RE = re.compile(r"[а-яa-z0-9]+")


def tokenize(text: str):
    return TOKEN_RE.findall(text.lower().replace("ё", "е"))


def train(samples: dict) -> dict:
    counts = {k: collections.Counter(w for s in v for w in tokenize(s)) for k, v in samples.items()}
    vocab = sorted(set().union(*counts.values()))
    return {
        "vocab": vocab,
        "classes": {
            k: {"total": sum(c.values()), "counts": dict(c)} for k, c in counts.items()
        },
        "samples": sum(len(v) for v in samples.values()),
    }


def main():
    samples = json.loads(DATASET.read_text(encoding="utf-8"))
    model = train(samples)
    OUT.write_text(json.dumps(model, ensure_ascii=False), encoding="utf-8")
    print(f"Trained {model['samples']} examples; {len(model['vocab'])} tokens; {len(model['classes'])} classes -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
