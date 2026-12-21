"""Сравнение кандидатов классификатора намерений на одной обучающей выборке.

Кандидаты:
1. Multinomial Naive Bayes на словах (алгоритм прототипа v1).
2. Linear SVM на TF-IDF слов+символьных n-грамм (sklearn, тяжёлый для встраивания).
3. Hashed logistic regression v2 (выбран: компактный JSON, 115 КБ, без зависимостей в Rust).

Метрики: 5-fold CV на train, accuracy и macro-F1 на отдельном holdout (120 фраз).
Запуск: python ml/evaluation/compare_models.py
"""
from __future__ import annotations

import json
import pathlib
import sys
import time
import warnings

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml" / "training"))
DATASET = ROOT / "ml" / "datasets" / "advisor_intents_ru.json"
HOLDOUT = ROOT / "ml" / "evaluation" / "holdout.json"
OUT = ROOT / "ml" / "evaluation" / "model_comparison.json"

from train_advisor import DIM, REG_C, build_idf, normalize, vectorize_docs  # noqa: E402


def load() -> tuple[list[str], list[str], list[str], list[str]]:
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    holdout = json.loads(HOLDOUT.read_text(encoding="utf-8"))
    classes = list(data.keys())
    x_train = [normalize(p) for c in classes for p in data[c]]
    y_train = [c for c in classes for _ in data[c]]
    x_test = [normalize(p) for c in classes for p in holdout[c]]
    y_test = [c for c in classes for _ in holdout[c]]
    return x_train, y_train, x_test, y_test


class HashedFeatures:
    """sklearn-совместимое преобразование «текст → hashed tf-idf» для CV."""

    def fit(self, docs, y=None):
        self.idf_ = build_idf(list(docs), DIM)
        return self

    def transform(self, docs):
        return vectorize_docs(list(docs), self.idf_, DIM)

    def fit_transform(self, docs, y=None):
        return self.fit(docs).transform(docs)


def hashed_lr(x_train: list[str], y_train: list[str], x_test: list[str]) -> tuple[np.ndarray, int]:
    classes = sorted(set(y_train))
    c2i = {c: i for i, c in enumerate(classes)}
    y = np.array([c2i[c] for c in y_train])
    idf = build_idf(x_train, DIM)
    xtr = vectorize_docs(x_train, idf, DIM)
    xte = vectorize_docs(x_test, idf, DIM)
    clf = LogisticRegression(C=REG_C, max_iter=4000).fit(xtr, y)
    pred = [classes[i] for i in clf.predict(xte)]
    model_bytes = len(json.dumps({"idf": idf.tolist(), "coef": clf.coef_.tolist()}).encode("utf-8"))
    return np.array(pred), model_bytes


def main() -> None:
    x_train, y_train, x_test, y_test = load()
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=2026)
    results = {}

    def evaluate(name: str, pipeline, model_bytes: int, pred: list[str]) -> None:
        started = time.perf_counter()
        cv_scores = cross_val_score(pipeline, x_train, y_train, cv=cv, n_jobs=4)
        results[name] = {
            "train_samples": len(x_train),
            "holdout_samples": len(x_test),
            "cv5_accuracy": round(float(cv_scores.mean()), 4),
            "holdout_accuracy": round(float(accuracy_score(y_test, pred)), 4),
            "holdout_macro_f1": round(float(f1_score(y_test, pred, average="macro")), 4),
            "holdout_errors": int(sum(a != b for a, b in zip(y_test, pred))),
            "approx_model_bytes": model_bytes,
            "cv_seconds": round(time.perf_counter() - started, 2),
        }

    nb_pipe = Pipeline([
        ("tfidf", TfidfVectorizer(token_pattern=r"[а-яa-z0-9]+", ngram_range=(1, 1))),
        ("clf", MultinomialNB(alpha=0.3)),
    ])
    nb_pipe.fit(x_train, y_train)
    evaluate("multinomial_nb_words_v1", nb_pipe, 45_000, list(nb_pipe.predict(x_test)))

    svm_pipe = Pipeline([
        ("features", FeatureUnion([
            ("word", TfidfVectorizer(token_pattern=r"[а-яa-z0-9]+", ngram_range=(1, 2), sublinear_tf=True)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=2)),
        ])),
        ("clf", LinearSVC(C=1.0)),
    ])
    svm_pipe.fit(x_train, y_train)
    evaluate("linear_svm_word_char_sklearn", svm_pipe, 1_200_000, list(svm_pipe.predict(x_test)))

    pred_lr, lr_bytes = hashed_lr(x_train, y_train, x_test)
    lr_pipe = Pipeline([
        ("features", HashedFeatures()),
        ("clf", LogisticRegression(C=REG_C, max_iter=4000)),
    ])
    evaluate("hashed_logreg_word_char3_v2", lr_pipe, lr_bytes, list(pred_lr))

    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    for name, row in results.items():
        print(
            f"{name:34s} cv5={row['cv5_accuracy']:.4f} "
            f"holdout={row['holdout_accuracy']:.4f} f1={row['holdout_macro_f1']:.4f} "
            f"bytes~{row['approx_model_bytes']}"
        )


if __name__ == "__main__":
    main()
