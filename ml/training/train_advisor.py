"""Обучение классификатора намерений Fiduce Agro v2 (hashed logistic regression).

Признаки: unigrams слов + символьные 3-граммы слова в границах (` word `),
хеширование FNV-1a 32 в dim=2048 измерений, idf со сглаживанием, L2-нормировка.
Модель — multinomial logistic regression (sklearn), температура калибруется
по out-of-fold предсказаниям на обучающей выборке (holdout не используется).

Результат: fiduce-agro/model.json (тот же файл читают Rust-ядро и JS-резерв).
Зависимости обучения: numpy, scikit-learn (только для разработки).
Запуск: python ml/training/train_advisor.py
"""
from __future__ import annotations

import json
import math
import pathlib
import re
import sys

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml"))
from normalization import normalize_text, normalize_tokens  # noqa: E402

DATASET = ROOT / "ml" / "datasets" / "advisor_intents_ru.json"
OUT = ROOT / "fiduce-agro" / "model.json"
DIM = 2048
REG_C = 8.0
TOKEN_RE = re.compile(r"[а-яa-z0-9]+")


def normalize(text: str) -> str:
    return normalize_text(text)


def words(text: str) -> list[str]:
    return normalize_tokens(TOKEN_RE.findall(normalize(text)))


def features(text: str) -> list[str]:
    out: list[str] = []
    for word in words(text):
        out.append("w:" + word)
        padded = " " + word + " "
        for i in range(len(padded) - 2):
            out.append("c:" + padded[i : i + 3])
    return out


def fnv1a32(feature: str) -> int:
    h = 2166136261
    for byte in feature.encode("utf-8"):
        h ^= byte
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def counts_vector(text: str, dim: int) -> dict[int, int]:
    vec: dict[int, int] = {}
    for feature in features(text):
        idx = fnv1a32(feature) % dim
        vec[idx] = vec.get(idx, 0) + 1
    return vec


def build_idf(docs: list[str], dim: int) -> np.ndarray:
    df = np.zeros(dim, dtype=np.float64)
    for text in docs:
        for idx in counts_vector(text, dim):
            df[idx] += 1
    n = len(docs)
    return np.log((1.0 + n) / (1.0 + df)) + 1.0


def vectorize_docs(docs: list[str], idf: np.ndarray, dim: int) -> np.ndarray:
    matrix = np.zeros((len(docs), dim), dtype=np.float64)
    for row, text in enumerate(docs):
        for idx, count in counts_vector(text, dim).items():
            matrix[row, idx] = (1.0 + math.log(count)) * idf[idx]
        norm = np.linalg.norm(matrix[row])
        if norm > 0:
            matrix[row] /= norm
    return matrix


def softmax(logits: np.ndarray, temperature: float) -> np.ndarray:
    scaled = logits / max(temperature, 1e-6)
    scaled = scaled - scaled.max(axis=-1, keepdims=True)
    exp = np.exp(scaled)
    return exp / exp.sum(axis=-1, keepdims=True)


def log_loss(y: np.ndarray, probs: np.ndarray) -> float:
    picked = probs[np.arange(len(y)), y]
    return float(-np.mean(np.log(np.clip(picked, 1e-12, 1.0))))


def fit_temperature(oof_logits: np.ndarray, y: np.ndarray) -> float:
    best_t, best_loss = 1.0, float("inf")
    for t in np.arange(0.4, 3.01, 0.02):
        loss = log_loss(y, softmax(oof_logits, float(t)))
        if loss < best_loss - 1e-9:
            best_t, best_loss = float(t), loss
    return round(best_t, 2)


def main() -> None:
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    classes = list(data.keys())
    class_to_idx = {c: i for i, c in enumerate(classes)}
    docs: list[str] = []
    y: list[int] = []
    for cls in classes:
        for phrase in data[cls]:
            docs.append(normalize(phrase))
            y.append(class_to_idx[cls])
    y_arr = np.array(y)

    idf = build_idf(docs, DIM)
    x = vectorize_docs(docs, idf, DIM)

    # Калибровка температуры по out-of-fold логитам (5-fold, стратификация).
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=2026)
    oof_logits = np.zeros((len(docs), len(classes)), dtype=np.float64)
    for train_idx, valid_idx in folds.split(x, y_arr):
        clf = LogisticRegression(C=REG_C, max_iter=4000)
        clf.fit(x[train_idx], y_arr[train_idx])
        oof_logits[valid_idx] = clf.decision_function(x[valid_idx])
    temperature = fit_temperature(oof_logits, y_arr)

    clf = LogisticRegression(C=REG_C, max_iter=4000)
    clf.fit(x, y_arr)
    if list(clf.classes_) != list(range(len(classes))):
        raise SystemExit("unexpected class order from sklearn")

    oof_probs = softmax(oof_logits, temperature)
    oof_acc = float(np.mean(np.argmax(oof_probs, axis=1) == y_arr))
    oof_classes = sorted(set(y_arr.tolist()))

    # Порог уверенности для unknown подбираем по OOF (максимум accuracy),
    # класс unknown остаётся отдельным классом модели.
    # Берём минимальный порог, дающий максимум OOF accuracy: он сохраняет
    # максимум полезных ответов и не подгоняется под holdout.
    best_threshold, best_acc = 0.5, -1.0
    unknown_idx = classes.index("unknown")
    for thr in np.arange(0.30, 0.86, 0.01):
        pred = np.argmax(oof_probs, axis=1)
        pred = np.where(oof_probs[np.arange(len(pred)), pred] < thr, unknown_idx, pred)
        acc = float(np.mean(pred == y_arr))
        if acc > best_acc + 1e-9:
            best_threshold, best_acc = round(float(thr), 2), acc

    coef = np.round(clf.coef_, 5)
    intercept = np.round(clf.intercept_, 5)
    idf_rounded = np.round(idf, 5)

    model = {
        "version": 2,
        "algorithm": "hashed_logistic_regression",
        "features": "word-unigrams+char3-in-word-boundaries",
        "hash": "fnv1a32",
        "dim": DIM,
        "samples": len(docs),
        "classes": classes,
        "idf": [float(v) for v in idf_rounded],
        "coef": [[float(v) for v in row] for row in coef],
        "intercept": [float(v) for v in intercept],
        "temperature": temperature,
        "threshold": best_threshold,
        "calibration": {
            "oof_accuracy": round(oof_acc, 4),
            "oof_accuracy_with_threshold": round(best_acc, 4),
            "oof_logloss": round(log_loss(y_arr, softmax(oof_logits, temperature)), 4),
            "fold": 5,
            "seed": 2026,
        },
    }
    OUT.write_text(json.dumps(model, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(
        f"Trained {model['samples']} samples, {len(classes)} classes, dim={DIM}; "
        f"temperature={temperature}, threshold={best_threshold}, "
        f"OOF acc={oof_acc:.4f} (with threshold {best_acc:.4f}); "
        f"model={OUT.stat().st_size} bytes -> {OUT.relative_to(ROOT)}"
    )


if __name__ == "__main__":
    main()
