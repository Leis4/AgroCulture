//! Локальный ML-классификатор намерений (Multinomial Naive Bayes).
//!
//! Модель обучается скриптом `fiduce-agro/train.py` и встраивается в
//! приложение на этапе компиляции (`fiduce-agro/model.json`), поэтому
//! инференс не требует файлов на диске, сети или Python.

use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::sync::OnceLock;

const MODEL_JSON: &str = include_str!("../../fiduce-agro/model.json");

/// Порог отрыва лучшего класса от второго (как в прототипе).
pub const UNKNOWN_MARGIN: f64 = 0.15;

#[derive(Deserialize, Clone, Debug)]
pub struct NbClass {
    pub total: f64,
    pub counts: BTreeMap<String, f64>,
}

#[derive(Deserialize, Clone, Debug)]
pub struct NbModel {
    pub vocab: Vec<String>,
    pub classes: BTreeMap<String, NbClass>,
    pub samples: usize,
}

#[derive(Serialize, Clone, Debug)]
pub struct Classification {
    pub intent: String,
    pub known_tokens: Vec<String>,
    pub scores: Vec<(String, f64)>,
    pub margin: f64,
}

impl NbModel {
    pub fn from_json(json: &str) -> Result<Self, String> {
        serde_json::from_str(json).map_err(|e| format!("model.json: {e}"))
    }

    pub fn parse(json: &str) -> Result<Self, String> {
        Self::from_json(json)
    }
}

/// Встроенная модель (ленивая инициализация один раз за процесс).
pub fn model() -> &'static NbModel {
    static MODEL: OnceLock<NbModel> = OnceLock::new();
    MODEL.get_or_init(|| {
        NbModel::from_json(MODEL_JSON).unwrap_or_else(|_| NbModel {
            vocab: vec![],
            classes: BTreeMap::new(),
            samples: 0,
        })
    })
}

pub fn model_samples() -> usize {
    model().samples
}

/// Токенизация, эквивалентная JS: нижний регистр, ё→е, серии [а-яa-z0-9].
pub fn tokenize(text: &str) -> Vec<String> {
    let lower = text.to_lowercase().replace('ё', "е");
    let mut out = Vec::new();
    let mut cur = String::new();
    for ch in lower.chars() {
        let is_word = ch.is_ascii_alphanumeric() || ('а'..='я').contains(&ch);
        if is_word {
            cur.push(ch);
        } else if !cur.is_empty() {
            out.push(std::mem::take(&mut cur));
        }
    }
    if !cur.is_empty() {
        out.push(cur);
    }
    out
}

pub fn classify_with(model: &NbModel, question: &str) -> Classification {
    let tokens = tokenize(question);
    let vocab: std::collections::BTreeSet<&str> = model.vocab.iter().map(|s| s.as_str()).collect();
    let known: Vec<String> = tokens
        .iter()
        .filter(|w| vocab.contains(w.as_str()))
        .cloned()
        .collect();
    if known.is_empty() || model.classes.len() < 2 {
        return Classification {
            intent: "unknown".into(),
            known_tokens: known,
            scores: vec![],
            margin: 0.0,
        };
    }
    let v = model.vocab.len() as f64;
    let mut scores: Vec<(String, f64)> = model
        .classes
        .iter()
        .map(|(k, c)| {
            let s: f64 = known
                .iter()
                .map(|w| {
                    let count = c.counts.get(w).copied().unwrap_or(0.0);
                    ((count + 1.0) / (c.total + v)).ln()
                })
                .sum();
            (k.clone(), s)
        })
        .collect();
    scores.sort_by(|a, b| b.1.total_cmp(&a.1).then_with(|| a.0.cmp(&b.0)));
    let margin = if scores.len() >= 2 {
        scores[0].1 - scores[1].1
    } else {
        1.0
    };
    let intent = if margin < UNKNOWN_MARGIN {
        "unknown".to_string()
    } else {
        scores[0].0.clone()
    };
    Classification {
        intent,
        known_tokens: known,
        scores,
        margin,
    }
}

/// Классификация запроса встроенной моделью.
pub fn classify(question: &str) -> Classification {
    classify_with(model(), question)
}

/// Отладочная проверка: вероятность классов не нужна, возвращаем intent.
pub fn intent(question: &str) -> String {
    classify(question).intent
}
