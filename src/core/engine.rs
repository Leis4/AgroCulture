//! Сборка полного производного результата для интерфейса.
//!
//! Один вызов `evaluate(&state)` возвращает всё, что нужно UI: прогнозы по
//! полям и сценариям, экономику, проверки, аналитику, ограничения и ответы
//! советника. Это позволяет интерфейсу не дублировать математику.

use crate::core::advisor::advice_text;
use crate::core::analytics::{
    crop_summary, field_breakdown, forecast_chart, risks, sensitivity, CropSummary, FieldBreakdown,
    ForecastChart, RiskItem, SensitivityRow,
};
use crate::core::checks::{three_checks, CheckResult};
use crate::core::economics::{farm_economics, Economics};
use crate::core::ml::model;
use crate::core::model::State;
use crate::core::reports::report_text;
use crate::core::scenarios::{scenario_key, BASE, SCENARIOS};
use crate::core::validation::{validate_state, Issue};
use crate::core::yield_model::{calc_field, factor_label, FieldYield};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct EngineDerived {
    /// id поля (строкой) → ключ сценария → {y, t, missing}
    pub fields: BTreeMap<String, BTreeMap<String, FieldYield>>,
    /// ключ сценария → экономика хозяйства {t, a, y, r, c, p, profitability, warnings}
    pub scenarios: BTreeMap<String, Economics>,
    pub checks: Vec<CheckResult>,
    /// intent → текстовый ответ советника
    pub advice: BTreeMap<String, String>,
    pub limitations: String,
    pub sensitivity: Vec<SensitivityRow>,
    pub breakdown: Vec<FieldBreakdown>,
    pub crops: Vec<CropSummary>,
    pub risks: Vec<RiskItem>,
    pub chart: ForecastChart,
    pub validation: Vec<Issue>,
    pub report: String,
    pub model_samples: usize,
    pub model_note: String,
    pub app_version: String,
}

pub fn limitations_text(state: &State) -> String {
    let rows: Vec<String> = state
        .fields
        .iter()
        .filter_map(|f| {
            let m = calc_field(f, BASE).missing;
            if m.is_empty() {
                None
            } else {
                Some(format!("{} ({})", f.name, m.len()))
            }
        })
        .collect();
    let missing = if rows.is_empty() {
        "Пустых коэффициентов нет; это не подтверждает точность.".to_string()
    } else {
        format!("Отсутствующие факторы: {}. Принято 1,00.", rows.join("; "))
    };
    format!(
        "Коэффициенты — экспертные ориентиры; откалибруйте их по полевым измерениям. NDVI не входит в формулу. {} Уточните агрохимический анализ, осадки, сорт и историю урожайности.",
        missing
    )
}

/// Полный производный результат для состояния.
pub fn evaluate(state: &State) -> EngineDerived {
    let scenarios_keys: Vec<f64> = SCENARIOS.iter().map(|(_, k, _)| *k).collect();
    let mut fields_map: BTreeMap<String, BTreeMap<String, FieldYield>> = BTreeMap::new();
    for f in &state.fields {
        let mut per_scenario = BTreeMap::new();
        for &k in &scenarios_keys {
            per_scenario.insert(scenario_key(k), calc_field(f, k));
        }
        fields_map.insert(f.id.to_string(), per_scenario);
    }

    let mut scenarios: BTreeMap<String, Economics> = BTreeMap::new();
    for &k in &scenarios_keys {
        scenarios.insert(scenario_key(k), farm_economics(&state.fields, k));
    }

    let mut advice: BTreeMap<String, String> = BTreeMap::new();
    for intent in [
        "yield", "weather", "soil", "money", "risks", "data", "list", "unknown",
    ] {
        advice.insert(intent.to_string(), advice_text(state, intent));
    }

    // Подсказки о недостающих факторах для каждого поля.
    let mut limitations = limitations_text(state);
    let missing_notes: Vec<String> = state
        .fields
        .iter()
        .filter_map(|f| {
            let m = calc_field(f, BASE).missing;
            if m.is_empty() {
                None
            } else {
                let names: Vec<&str> = m.iter().map(|k| factor_label(k)).collect();
                Some(format!(
                    "Поле «{}»: нет данных ({}). Принято 1,00.",
                    f.name,
                    names.join(", ")
                ))
            }
        })
        .collect();
    if !missing_notes.is_empty() {
        limitations.push(' ');
        limitations.push_str(&missing_notes.join(" "));
    }

    let model = model();
    EngineDerived {
        fields: fields_map,
        scenarios,
        checks: three_checks(state),
        advice,
        limitations,
        sensitivity: sensitivity(&state.fields),
        breakdown: state
            .fields
            .iter()
            .map(|f| field_breakdown(f, BASE))
            .collect(),
        crops: crop_summary(&state.fields, BASE),
        risks: risks(state),
        chart: forecast_chart(&state.fields),
        validation: validate_state(state),
        report: report_text(state),
        model_samples: model.samples,
        model_note: crate::core::advisor::model_note(),
        app_version: env!("CARGO_PKG_VERSION").to_string(),
    }
}
