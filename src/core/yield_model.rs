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

/// Урожайность поля при сценарии `scenario` (0.8 / 1.0 / 1.15).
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
