//! Мультипликативная модель урожайности:
//!
//! `Y = max(0, Y_base) × K_soil × K_weather × K_seed × K_agro × K_scenario`
//! `Q = Y × max(0, S)`
//!
//! Отсутствующий коэффициент заменяется нейтральным 1,00 и попадает
//! в список `missing`, чтобы интерфейс показал допущение.

use crate::core::model::Field;
use serde::{Deserialize, Serialize};

/// Порядок факторов совпадает с прототипом.
pub const FACTORS: [&str; 4] = ["soil", "weather", "seed", "tech"];

/// Человекочитаемые названия факторов.
pub fn factor_label(key: &str) -> &'static str {
    match key {
        "soil" => "почва",
        "weather" => "погода",
        "seed" => "сорт",
        "tech" => "агротехника",
        "base" => "базовая урожайность",
        _ => "фактор",
    }
}

/// Значение коэффициента поля или None, если данных нет.
pub fn coefficient(f: &Field, key: &str) -> Option<f64> {
    match key {
        "soil" => f.soil,
        "weather" => f.weather,
        "seed" => f.seed,
        "tech" => f.tech,
        _ => None,
    }
}

fn effective(v: Option<f64>) -> f64 {
    match v {
        Some(x) if x.is_finite() && x >= 0.0 => x,
        _ => 1.0,
    }
}

/// Урожайность поля при сценарии `scenario` (0.65 / 0.80 / 1.0 / 1.15 / 1.30).
pub fn yield_per_hectare(f: &Field, scenario: f64) -> f64 {
    let base = if f.base.is_finite() {
        f.base.max(0.0)
    } else {
        0.0
    };
    let mut y = base.min(MAX_YIELD);
    for k in FACTORS {
        y *= effective(coefficient(f, k));
        // Защита от переполнения при экстремальных (в т.ч. ошибочных) входах:
        // модель остаётся конечной, а валидация отдельно предупреждает о них.
        if !y.is_finite() || y > MAX_YIELD {
            y = MAX_YIELD;
        }
    }
    let y = y * scenario;
    if !y.is_finite() {
        MAX_YIELD
    } else {
        y.clamp(0.0, MAX_YIELD)
    }
}

/// Технический потолок урожайности/сбора для защиты от переполнения f64
/// (т/га и т). Реальные агрономические значения на порядки ниже.
pub const MAX_YIELD: f64 = 1.0e12;

/// Валовой сбор поля: урожайность × неотрицательная площадь.
pub fn field_volume(f: &Field, scenario: f64) -> f64 {
    let area = if f.area.is_finite() {
        f.area.max(0.0)
    } else {
        0.0
    };
    let volume = yield_per_hectare(f, scenario) * area;
    if volume.is_finite() {
        volume.clamp(0.0, MAX_YIELD)
    } else {
        MAX_YIELD
    }
}

/// Список факторов с отсутствующими данными (в каноническом порядке).
pub fn missing_factors(f: &Field) -> Vec<String> {
    FACTORS
        .iter()
        .filter(|k| coefficient(f, k).is_none())
        .map(|k| k.to_string())
        .collect()
}

/// Результат расчёта по полю.
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct FieldYield {
    pub y: f64,
    pub t: f64,
    pub missing: Vec<String>,
}

pub fn calc_field(f: &Field, scenario: f64) -> FieldYield {
    // Один расчёт урожайности на поле: раньше yield_per_hectare вызывался дважды
    // (напрямую и внутри field_volume). Формула и защита от переполнения те же.
    let y = yield_per_hectare(f, scenario);
    let area = if f.area.is_finite() {
        f.area.max(0.0)
    } else {
        0.0
    };
    let volume = y * area;
    let t = if volume.is_finite() {
        volume.clamp(0.0, MAX_YIELD)
    } else {
        MAX_YIELD
    };
    FieldYield {
        y,
        t,
        missing: missing_factors(f),
    }
}

/// Взвешенная средняя урожайность хозяйства: ΣQ / ΣS (0 при ΣS = 0).
pub fn average_yield(total_volume: f64, total_area: f64) -> f64 {
    if total_area > 0.0 && total_area.is_finite() {
        total_volume / total_area
    } else {
        0.0
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::core::model::Field;

    fn sample(base: f64, area: f64, soil: Option<f64>, weather: Option<f64>) -> Field {
        let mut f = Field::default();
        f.id = 1;
        f.name = "Тест".into();
        f.crop = "Пшеница".into();
        f.area = area;
        f.base = base;
        f.soil = soil;
        f.weather = weather;
        f.seed = Some(0.95);
        f.tech = Some(1.05);
        f
    }

    /// После оптимизации calc_field (одно вычисление yield_per_hectare) объём
    /// и список отсутствующих факторов обязаны бит-в-бит совпадать с field_volume.
    #[test]
    fn calc_field_matches_field_volume_on_deterministic_grid() {
        let mut seed = 0x9E37_79B9_7F4A_7C15u64;
        let mut next = |lo: f64, hi: f64| -> f64 {
            seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            let u = (seed >> 11) as f64 / (1u64 << 53) as f64;
            lo + (hi - lo) * u
        };
        for i in 0..4000 {
            let base = match i % 11 {
                0 => 0.0,
                1 => -3.5,
                2 => f64::NAN,
                3 => f64::INFINITY,
                _ => next(0.0, 12.0),
            };
            let area = match i % 9 {
                0 => 0.0,
                1 => -10.0,
                2 => f64::NAN,
                3 => f64::INFINITY,
                _ => next(0.5, 500.0),
            };
            let scenario = if i % 17 == 0 { f64::INFINITY } else { next(0.5, 1.5) };
            let soil = match i % 5 { 0 => None, _ => Some(next(0.4, 1.6)) };
            let weather = match i % 7 { 0 => None, 1 => Some(f64::NAN), _ => Some(next(0.4, 1.6)) };
            let f = sample(base, area, soil, weather);
            let got = calc_field(&f, scenario);
            let expected_y = yield_per_hectare(&f, scenario);
            let expected_t = field_volume(&f, scenario);
            assert_eq!(got.y.to_bits(), expected_y.to_bits(), "i={i} y");
            assert_eq!(got.t.to_bits(), expected_t.to_bits(), "i={i} t");
            assert!(got.t.is_finite() && (0.0..=MAX_YIELD).contains(&got.t), "i={i} bounds");
            assert_eq!(got.missing, missing_factors(&f), "i={i} missing");
        }
    }

    #[test]
    fn calculator_handles_empty_factor_list_without_allocation_for_full_field() {
        let f = sample(4.5, 100.0, Some(1.05), Some(0.9));
        let got = calc_field(&f, 1.0);
        assert!(got.missing.is_empty());
        assert!((got.y - 4.5 * 1.05 * 0.9 * 0.95 * 1.05).abs() < 1e-12);
        assert!((got.t - got.y * 100.0).abs() < 1e-9);
    }
}

// ===== ru-форматирование =====

pub fn fmt_ru(value: f64, max_digits: usize) -> String {
    if !value.is_finite() {
        return "0".into();
    }
    let negative = value < 0.0;
    let abs = value.abs();
    let rounded = format!("{:.*}", max_digits, abs);
    let (int_part, frac_part) = match rounded.split_once('.') {
        Some((i, f)) => (i, f.trim_end_matches('0')),
        None => (rounded.as_str(), ""),
    };
    let mut grouped = String::new();
    let len = int_part.len();
    for (i, ch) in int_part.chars().enumerate() {
        if i > 0 && (len - i) % 3 == 0 {
            grouped.push('\u{00A0}');
        }
        grouped.push(ch);
    }
    let is_zero = grouped.chars().all(|c| c == '0') && frac_part.is_empty();
    let mut out = String::new();
    if negative && !is_zero {
        out.push('-');
    }
    out.push_str(&grouped);
    if !frac_part.is_empty() {
        out.push(',');
        out.push_str(frac_part);
    }
    out
}

/// Округление до заданного числа знаков (полувверх для неотрицательных).
pub fn round_to(value: f64, digits: i32) -> f64 {
    if !value.is_finite() {
        return 0.0;
    }
    let m = 10f64.powi(digits);
    (value * m).round() / m
}
