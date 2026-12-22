//! Три обязательные конкурсные проверки.
//!
//! Каждая проверка возвращает вход, ожидание, факт и статус.

use crate::core::yield_model::fmt_ru;
use crate::core::model::{Field, State};
use crate::core::yield_model::{calc_field, FieldYield};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct CheckResult {
    pub id: String,
    pub name: String,
    pub input: String,
    pub expected: String,
    pub actual: String,
    pub ok: bool,
}

/// Проверка №1: два поля с разными культурами — отдельная урожайность,
/// отдельный сбор и корректный общий объём.
pub fn check_two_fields(fields: &[Field]) -> CheckResult {
    let per_field: Vec<f64> = fields.iter().map(|f| calc_field(f, 1.0).t).collect();
    let total: f64 = per_field.iter().sum();
    // Независимый оракул: base × площадь × коэффициенты, без вызова calc_field.
    let expected: f64 = fields
        .iter()
        .map(|f| {
            f.area.max(0.0)
                * f.base.max(0.0)
                * f.soil.unwrap_or(1.0)
                * f.weather.unwrap_or(1.0)
                * f.seed.unwrap_or(1.0)
                * f.tech.unwrap_or(1.0)
        })
        .sum();
    let crops: BTreeSet<&str> = fields.iter().map(|f| f.crop.as_str()).collect();
    let distinct = fields.len() >= 2 && crops.len() >= 2;
    let sum_ok = per_field.iter().sum::<f64>() == total
        && (total - expected).abs() <= 1e-6 * expected.abs().max(1.0);
    let ok = distinct && sum_ok;
    let input = fields
        .iter()
        .map(|f| format!("{} {} га", f.crop, fmt_ru(f.area, 2)))
        .collect::<Vec<_>>()
        .join("; ");
    CheckResult {
        id: "two_fields".into(),
        name: "Два участка и общий объём".into(),
        input,
        expected: format!(
            "{} т (независимо: площадь × база × коэффициенты), ≥2 культуры",
            fmt_ru(expected, 2)
        ),
        actual: format!("{} т; {} культуры", fmt_ru(total, 2), crops.len()),
        ok,
    }
}

/// Проверка №2: удвоение площади поля сохраняет урожайность (т/га)
/// и удваивает валовой сбор при неизменных остальных условиях.
pub fn check_area_doubling(field: &Field) -> CheckResult {
    let a: FieldYield = calc_field(field, 1.0);
    let doubled_field = Field {
        area: (field.area.max(0.0)) * 2.0,
        ..field.clone()
    };
    let doubled = calc_field(&doubled_field, 1.0);
    let ok = (doubled.y - a.y).abs() < 1e-8 && (doubled.t - a.t * 2.0).abs() < 1e-8;
    CheckResult {
        id: "area_doubling".into(),
        name: "Удвоение площади".into(),
        input: format!(
            "{} → {} га",
            fmt_ru(field.area, 2),
            fmt_ru(field.area.max(0.0) * 2.0, 2)
        ),
        expected: format!("{} т/га; {} т", fmt_ru(a.y, 2), fmt_ru(a.t * 2.0, 2)),
        actual: format!("{} т/га; {} т", fmt_ru(doubled.y, 2), fmt_ru(doubled.t, 2)),
        ok,
    }
}

/// Проверка №3: отсутствие исходных данных — коэффициент 1,00,
/// видимое предупреждение и список уточнений.
pub fn check_missing_factor(field: &Field) -> CheckResult {
    let mut missing_field = field.clone();
    missing_field.soil = None;
    let missing = calc_field(&missing_field, 1.0);
    let has_warning = missing.missing.iter().any(|k| k == "soil");
    let ok = has_warning
        && (missing.y
            - calc_field(
                &Field {
                    soil: Some(1.0),
                    ..missing_field.clone()
                },
                1.0,
            )
            .y)
            .abs()
            < 1e-8;
    CheckResult {
        id: "missing_factor".into(),
        name: "Отсутствующий фактор".into(),
        input: "Почва: нет данных".into(),
        expected: "Коэффициент 1,00 и предупреждение".into(),
        actual: if has_warning {
            "Почва: отсутствует; принято 1,00".into()
        } else {
            "Нет предупреждения".into()
        },
        ok,
    }
}

/// Все три проверки для состояния (первые три строки совпадают с прототипом).
pub fn three_checks(state: &State) -> Vec<CheckResult> {
    let Some(first) = state.fields.first() else {
        return vec![
            CheckResult {
                id: "two_fields".into(),
                name: "Два участка и общий объём".into(),
                input: String::new(),
                expected: "≥2 культуры, сумма отдельных сборов".into(),
                actual: "Нет полей".into(),
                ok: false,
            },
            CheckResult {
                id: "area_doubling".into(),
                name: "Удвоение площади".into(),
                input: String::new(),
                expected: "Урожайность сохраняется, сбор ×2".into(),
                actual: "Нет полей".into(),
                ok: false,
            },
            CheckResult {
                id: "missing_factor".into(),
                name: "Отсутствующий фактор".into(),
                input: "Почва: нет данных".into(),
                expected: "Коэффициент 1,00 и предупреждение".into(),
                actual: "Нет полей".into(),
                ok: false,
            },
        ];
    };
    vec![
        check_two_fields(&state.fields),
        check_area_doubling(first),
        check_missing_factor(first),
    ]
}
