//! Локальный ML-классификатор намерений (hashed logistic regression v2).
//!
//! Модель обучается скриптом `ml/training/train_advisor.py` и встраивается в
//! приложение на этапе компиляции (`fiduce-agro/model.json`), поэтому инференс
//! не требует файлов, сети или Python. Признаки: unigrams слов и символьные
//! 3-граммы слова в границах (` word `), FNV-1a 32 → dim измерений, idf,
//! L2-нормировка, softmax с калиброванной температурой и порогом unknown.
//! Точный порядок операций совпадает с Python-оценкой и JS-резервом.

use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::sync::OnceLock;

const MODEL_JSON: &str = include_str!("../../fiduce-agro/model.json");

#[derive(Deserialize, Clone, Debug)]
pub struct LinearModel {
    pub version: u32,
    pub algorithm: String,
    pub samples: usize,
    pub dim: usize,
    pub classes: Vec<String>,
    pub idf: Vec<f64>,
    pub coef: Vec<Vec<f64>>,
    pub intercept: Vec<f64>,
    pub temperature: f64,
    pub threshold: f64,
}

#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Classification {
    /// Итоговое намерение с учётом порога unknown.
    pub intent: String,
    /// Класс-победитель argmax до порога.
    pub top_intent: String,
    /// Уверенность победителя (после температуры).
    pub confidence: f64,
    /// true, если победитель был заменён на unknown из-за низкой уверенности.
    pub thresholded: bool,
    /// Число слов в запросе.
    pub tokens: usize,
    /// Число различных хешированных признаков (слово + char3).
    pub known_features: usize,
    /// Вероятности классов по убыванию.
    pub scores: Vec<(String, f64)>,
    /// Сильнейшие положительные признаки победителя: (имя, вклад).
    pub evidence: Vec<(String, f64)>,
}

impl LinearModel {
    pub fn from_json(json: &str) -> Result<Self, String> {
        let model: Self = serde_json::from_str(json).map_err(|e| format!("model.json: {e}"))?;
        if model.classes.is_empty()
            || model.dim == 0
            || model.idf.len() != model.dim
            || model.coef.len() != model.classes.len()
            || model.intercept.len() != model.classes.len()
            || model.coef.iter().any(|row| row.len() != model.dim)
            || !model.temperature.is_finite()
            || model.temperature <= 0.0
        {
            return Err("model.json: некорректная структура модели".into());
        }
        Ok(model)
    }

    pub fn parse(json: &str) -> Result<Self, String> {
        Self::from_json(json)
    }
}

/// Встроенная модель (неизменяемая, потокобезопасная).
pub fn model() -> &'static LinearModel {
    static MODEL: OnceLock<LinearModel> = OnceLock::new();
    MODEL.get_or_init(|| {
        LinearModel::from_json(MODEL_JSON).unwrap_or_else(|_| LinearModel {
            version: 0,
            algorithm: "missing".into(),
            samples: 0,
            dim: 0,
            classes: vec![],
            idf: vec![],
            coef: vec![],
            intercept: vec![],
            temperature: 1.0,
            threshold: 1.0,
        })
    })
}

pub fn model_samples() -> usize {
    model().samples
}

pub fn model_version() -> u32 {
    model().version
}

/// Лексическая нормализация разговорных сокращений и частых опечаток.
/// Не меняет модель и не подменяет смысл: только приводит слово к форме,
/// встречающейся в обучающей выборке (зеркально повторяется в JS).
pub fn normalize_token(word: &str) -> &str {
    match word {
        "скок" | "скока" | "скоко" => "сколько",
        "че" | "чо" | "шо" => "что",
        "урож" => "урожай",
        "подсолн" => "подсолнечник",
        "погод" => "погода",
        "коэф" => "коэффициент",
        "зпиши" => "запиши",
        "дабавь" => "добавь",
        "напмни" => "напомни",
        "валовку" | "валовка" => "валовый",
        "хор" => "хорошо",
        "плох" => "плохо",
        _ => word,
    }
}

/// Токенизация, эквивалентная Python/JS: нижний регистр, ё→е, серии [а-яa-z0-9].
pub fn tokenize(text: &str) -> Vec<String> {
    let lower = text.to_lowercase().replace('ё', "е").replace("ск-ко", "сколько");
    let mut out = Vec::new();
    let mut cur = String::new();
    for ch in lower.chars() {
        let is_word = ch.is_ascii_alphanumeric() || ('а'..='я').contains(&ch);
        if is_word {
            cur.push(ch);
        } else if !cur.is_empty() {
            let raw = std::mem::take(&mut cur);
            out.push(normalize_token(&raw).to_string());
        }
    }
    if !cur.is_empty() {
        out.push(normalize_token(&cur).to_string());
    }
    out
}

/// FNV-1a 32-bit по UTF-8 байтам признака.
pub fn fnv1a32(feature: &str) -> u32 {
    let mut hash: u32 = 2_166_136_261;
    for byte in feature.as_bytes() {
        hash ^= u32::from(*byte);
        hash = hash.wrapping_mul(16_777_619);
    }
    hash
}

/// Ссылка на признак без выделения памяти: номер слова или (слово, позиция
/// 3-граммы). Имя признака строится только для объяснения топ-вкладов.
#[derive(Clone, Copy, Debug)]
enum FeatureRef {
    Word(u32),
    Gram(u32, u16),
}

fn fnv_word(word: &str) -> u32 {
    let mut hash: u32 = 2_166_136_261;
    for byte in b"w:" {
        hash ^= u32::from(*byte);
        hash = hash.wrapping_mul(16_777_619);
    }
    for byte in word.as_bytes() {
        hash ^= u32::from(*byte);
        hash = hash.wrapping_mul(16_777_619);
    }
    hash
}

fn fnv_gram(chars: [char; 3]) -> u32 {
    let mut hash: u32 = 2_166_136_261;
    for byte in b"c:" {
        hash ^= u32::from(*byte);
        hash = hash.wrapping_mul(16_777_619);
    }
    let mut buf = [0u8; 4];
    for ch in chars {
        for byte in ch.encode_utf8(&mut buf).as_bytes() {
            hash ^= u32::from(*byte);
            hash = hash.wrapping_mul(16_777_619);
        }
    }
    hash
}

/// Обходит признаки запроса без создания строк: для каждого слова — `w:` +
/// слово и `c:` + все 3-граммы строки « слово ». Вызывает `visit(индекс, ссылка)`.
fn visit_hashed_features<F: FnMut(usize, FeatureRef)>(tokens: &[String], dim: usize, mut visit: F) {
    if dim == 0 {
        return;
    }
    let mut stack: [char; 40] = [' '; 40];
    for (word_idx, word) in tokens.iter().enumerate() {
        let widx = word_idx as u32;
        visit(fnv_word(word) as usize % dim, FeatureRef::Word(widx));
        let len = word.chars().count();
        let total = len + 2;
        // « слово » на стеке для типичных слов, куча — только для очень длинных.
        let mut heap: Vec<char>;
        let padded: &[char] = if total <= stack.len() {
            stack[0] = ' ';
            for (slot, ch) in stack[1..1 + len].iter_mut().zip(word.chars()) {
                *slot = ch;
            }
            stack[1 + len] = ' ';
            &stack[..total]
        } else {
            heap = Vec::with_capacity(total);
            heap.push(' ');
            heap.extend(word.chars());
            heap.push(' ');
            &heap
        };
        if total >= 3 {
            for i in 0..=total - 3 {
                let gram = [padded[i], padded[i + 1], padded[i + 2]];
                visit(
                    fnv_gram(gram) as usize % dim,
                    FeatureRef::Gram(widx, i as u16),
                );
            }
        }
    }
}

fn feature_name(tokens: &[String], reference: FeatureRef) -> String {
    match reference {
        FeatureRef::Word(i) => format!(
            "w:{}",
            tokens.get(i as usize).map(String::as_str).unwrap_or("")
        ),
        FeatureRef::Gram(i, start) => {
            let word = tokens.get(i as usize).map(String::as_str).unwrap_or("");
            let padded: Vec<char> = format!(" {word} ").chars().collect();
            let start = start as usize;
            let gram: String = padded.get(start..start + 3).unwrap_or(&[]).iter().collect();
            format!("c:{gram}")
        }
    }
}

/// Признаки запроса: (индекс в модели, имя признака). Публичная обёртка для
/// диагностики и тестов; горячий путь инференса использует `visit_hashed_features`.
pub fn hashed_features(tokens: &[String], dim: usize) -> Vec<(usize, String)> {
    let mut out = Vec::new();
    visit_hashed_features(tokens, dim, |idx, reference| {
        out.push((idx, feature_name(tokens, reference)));
    });
    out
}

/// Разреженный вектор: индекс → (число вхождений, представитель признака).
fn vectorize(model: &LinearModel, tokens: &[String]) -> BTreeMap<usize, (usize, FeatureRef)> {
    let mut counts: BTreeMap<usize, (usize, FeatureRef)> = BTreeMap::new();
    visit_hashed_features(tokens, model.dim, |idx, reference| {
        counts
            .entry(idx)
            .and_modify(|entry| entry.0 += 1)
            .or_insert((1, reference));
    });
    counts
}

fn softmax(logits: &[f64]) -> Vec<f64> {
    let max = logits.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let exp: Vec<f64> = logits.iter().map(|z| (z - max).exp()).collect();
    let sum: f64 = exp.iter().sum();
    if sum > 0.0 && sum.is_finite() {
        exp.into_iter().map(|v| v / sum).collect()
    } else {
        vec![0.0; logits.len()]
    }
}

pub fn classify_with(model: &LinearModel, question: &str) -> Classification {
    let tokens = tokenize(question);
    if model.classes.is_empty() || model.dim == 0 {
        return Classification {
            intent: "unknown".into(),
            top_intent: "unknown".into(),
            confidence: 0.0,
            thresholded: true,
            tokens: tokens.len(),
            known_features: 0,
            scores: vec![],
            evidence: vec![],
        };
    }
    let counts = vectorize(model, &tokens);
    // Разреженный tf-idf с L2-нормировкой.
    let mut weighted: Vec<(usize, f64)> = counts
        .iter()
        .map(|(&idx, &(count, _))| {
            let value = (1.0 + (count as f64).ln()) * model.idf[idx];
            (idx, value)
        })
        .collect();
    let norm = weighted.iter().map(|(_, v)| v * v).sum::<f64>().sqrt();
    if norm > 0.0 && norm.is_finite() {
        for (_, value) in weighted.iter_mut() {
            *value /= norm;
        }
    }

    let inv_temp = 1.0 / model.temperature;
    let mut logits = Vec::with_capacity(model.classes.len());
    for (class_idx, row) in model.coef.iter().enumerate() {
        let dot: f64 = weighted.iter().map(|(idx, x)| x * row[*idx]).sum();
        logits.push((dot + model.intercept[class_idx]) * inv_temp);
    }
    let probs = softmax(&logits);
    let mut order: Vec<usize> = (0..model.classes.len()).collect();
    order.sort_by(|&a, &b| {
        probs[b]
            .total_cmp(&probs[a])
            .then_with(|| model.classes[a].cmp(&model.classes[b]))
    });
    let top_idx = order[0];
    let confidence = probs[top_idx];
    let top_intent = model.classes[top_idx].clone();
    let unknown_idx = model.classes.iter().position(|c| c == "unknown");
    let (intent, thresholded) = match unknown_idx {
        Some(u) if top_idx != u && confidence < model.threshold => ("unknown".to_string(), true),
        _ => (top_intent.clone(), false),
    };

    // Объяснимость: вклад признаков в логит класса-победителя (x * w).
    let mut contributions: Vec<(String, f64)> = weighted
        .iter()
        .map(|(idx, x)| {
            let value = x * model.coef[top_idx][*idx];
            let name = counts
                .get(idx)
                .map(|(_, reference)| feature_name(&tokens, *reference))
                .unwrap_or_else(|| format!("#{idx}"));
            (name, value)
        })
        .filter(|(_, value)| *value > 0.0)
        .collect();
    contributions.sort_by(|a, b| b.1.total_cmp(&a.1).then_with(|| a.0.cmp(&b.0)));
    // Для человека показываем в первую очередь целые слова (они читаемы),
    // и только если слов с положительным вкладом нет — символьные 3-граммы.
    let word_evidence: Vec<(String, f64)> = contributions
        .iter()
        .filter(|(name, _)| name.starts_with("w:"))
        .take(3)
        .cloned()
        .collect();
    let contributions: Vec<(String, f64)> = if word_evidence.is_empty() {
        contributions.into_iter().take(2).collect()
    } else {
        word_evidence
    };

    let scores = order
        .into_iter()
        .map(|i| (model.classes[i].clone(), probs[i]))
        .collect();
    Classification {
        intent,
        top_intent,
        confidence,
        thresholded,
        tokens: tokens.len(),
        known_features: counts.len(),
        scores,
        evidence: contributions,
    }
}

/// Классификация запроса встроенной моделью.
pub fn classify(question: &str) -> Classification {
    classify_with(model(), question)
}

/// Короткий идентификатор намерения.
pub fn intent(question: &str) -> String {
    classify(question).intent
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fnv_is_stable() {
        assert_eq!(fnv1a32("w:поле"), fnv1a32("w:поле"));
        assert_ne!(fnv1a32("w:поле"), fnv1a32("w:поля"));
        assert_eq!(fnv1a32(""), 2_166_136_261);
    }

    #[test]
    fn model_is_v2_and_loaded() {
        let m = model();
        assert_eq!(m.version, 2);
        assert_eq!(m.algorithm, "hashed_logistic_regression");
        assert_eq!(m.dim, 2048);
        assert_eq!(m.classes.len(), 8);
        assert!(m.samples >= 1900);
        assert!(m.threshold > 0.0 && m.threshold < 1.0);
    }

    #[test]
    fn probabilities_sum_to_one_and_sorted() {
        let c = classify("сколько прибыли у первого поля");
        let sum: f64 = c.scores.iter().map(|(_, p)| p).sum();
        assert!((sum - 1.0).abs() < 1e-6);
        assert!(c.scores.windows(2).all(|w| w[0].1 >= w[1].1));
        assert_eq!(c.intent, "money");
        assert!(c.confidence > 0.5);
        assert!(!c.thresholded);
    }

    #[test]
    fn gibberish_is_unknown() {
        let c = classify("фывапролдж");
        assert_eq!(c.intent, "unknown");
    }

    #[test]
    fn evidence_is_human_readable_features() {
        let c = classify("какие удобрения внести в почву");
        assert_eq!(c.intent, "soil");
        assert!(!c.evidence.is_empty());
        assert!(c
            .evidence
            .iter()
            .all(|(name, v)| name.starts_with("w:") || name.starts_with("c:") && *v > 0.0));
    }
}
