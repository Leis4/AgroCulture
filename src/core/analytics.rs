//! Аналитика: факторное разложение, чувствительность, сравнение культур,
//! риски и учебная динамика прогноза.

use crate::core::checks::three_checks;
use crate::core::economics::{all_scenarios, field_economics};
use crate::core::engine::{scenario_name, BAD, BASE, GOOD};
use crate::core::model::{Field, State, Task};
use crate::core::validation::validate_state;
use crate::core::yield_model::{
    calc_field, coefficient, factor_label, fmt_ru, yield_per_hectare, FACTORS,
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

/// Шаг факторного разложения.
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct FactorStep {
    pub factor: String,
    pub label: String,
    /// Коэффициент из данных поля (None — данных нет).
    pub coefficient: Option<f64>,
    /// Применённое значение (None → 1,00).
    pub effective: f64,
    /// Урожайность до шага, т/га.
    pub yield_before: f64,
    /// Урожайность после шага, т/га.
    pub yield_after: f64,
    /// Изменение урожайности на шаге, т/га.
    pub delta: f64,
    pub missing: bool,
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct FieldBreakdown {
    pub field_id: u64,
    pub name: String,
    pub crop: String,
    pub base_yield: f64,
    pub steps: Vec<FactorStep>,
    pub final_yield: f64,
    pub volume: f64,
    pub missing: Vec<String>,
}

/// Последовательное (цепное) разложение мультипликативной модели.
pub fn field_breakdown(f: &Field, scenario: f64) -> FieldBreakdown {
    let base = if f.base.is_finite() {
        f.base.max(0.0)
    } else {
        0.0
    };
    let mut current = base;
    let mut steps = Vec::new();
    for k in FACTORS {
        let raw = coefficient(f, k);
        let effective = match raw {
            Some(x) if x.is_finite() && x >= 0.0 => x,
            _ => 1.0,
        };
        let before = current;
        current *= effective;
        steps.push(FactorStep {
            factor: k.into(),
            label: factor_label(k).into(),
            coefficient: raw,
            effective,
            yield_before: before,
            yield_after: current,
            delta: current - before,
            missing: raw.is_none(),
        });
    }
    let before_scenario = current;
    let after_scenario = current * scenario;
    steps.push(FactorStep {
        factor: "scenario".into(),
        label: "сценарий".into(),
        coefficient: Some(scenario),
        effective: scenario,
        yield_before: before_scenario,
        yield_after: after_scenario,
        delta: after_scenario - before_scenario,
        missing: false,
    });
    FieldBreakdown {
        field_id: f.id,
        name: f.name.clone(),
        crop: f.crop.clone(),
        base_yield: base,
        steps,
        final_yield: after_scenario,
        volume: after_scenario * f.area.max(0.0),
        missing: calc_field(f, scenario).missing,
    }
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct SensitivityRow {
    pub field_id: u64,
    pub name: String,
    pub factor: String,
    pub label: String,
    pub baseline_yield: f64,
    pub yield_minus_10: f64,
    pub yield_plus_10: f64,
    pub volume_delta_plus_10: f64,
    pub volume_delta_minus_10: f64,
}

/// Чувствительность урожайности поля к изменению каждого коэффициента на ±10%.
/// Конечная величина изменения сбора: экстремальные входы (например, площадь
/// 1e308) не должны давать inf/NaN в отчёте и JSON.
fn finite_delta(value: f64) -> f64 {
    use crate::core::yield_model::MAX_YIELD;
    if value.is_finite() {
        value
    } else if value.is_nan() {
        0.0
    } else {
        value.signum() * MAX_YIELD
    }
}

pub fn sensitivity(fields: &[Field]) -> Vec<SensitivityRow> {
    let mut rows = Vec::new();
    for f in fields {
        let base_y = yield_per_hectare(f, 1.0);
        let area = f.area.max(0.0);
        for k in FACTORS {
            // Модель линейна по каждому коэффициенту, поэтому ±10% к
            // применённому коэффициенту (None → 1,00) дают ±10% урожайности.
            // Для отсутствующих данных это показывает потенциальный разброс.
            let _ = coefficient(f, k);
            let y_low = base_y * 0.9;
            let y_high = base_y * 1.1;
            rows.push(SensitivityRow {
                field_id: f.id,
                name: f.name.clone(),
                factor: k.into(),
                label: factor_label(k).into(),
                baseline_yield: base_y,
                yield_minus_10: y_low,
                yield_plus_10: y_high,
                volume_delta_plus_10: finite_delta((y_high - base_y) * area),
                volume_delta_minus_10: finite_delta((y_low - base_y) * area),
            });
        }
    }
    rows
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct CropSummary {
    pub crop: String,
    pub fields: usize,
    pub area: f64,
    pub volume: f64,
    pub avg_yield: f64,
    pub revenue: f64,
}

/// Сравнение культур (агрегация по названию культуры).
pub fn crop_summary(fields: &[Field], scenario: f64) -> Vec<CropSummary> {
    let mut map: BTreeMap<String, CropSummary> = BTreeMap::new();
    for f in fields {
        let y = calc_field(f, scenario);
        let area = f.area.max(0.0);
        let e = field_economics(f, scenario);
        let entry = map.entry(f.crop.clone()).or_insert_with(|| CropSummary {
            crop: f.crop.clone(),
            fields: 0,
            area: 0.0,
            volume: 0.0,
            avg_yield: 0.0,
            revenue: 0.0,
        });
        entry.fields += 1;
        entry.area += area;
        entry.volume += y.t;
        entry.revenue += e.revenue;
    }
    let mut out: Vec<CropSummary> = map.into_values().collect();
    for c in &mut out {
        c.avg_yield = if c.area > 0.0 { c.volume / c.area } else { 0.0 };
    }
    out.sort_by(|a, b| b.volume.total_cmp(&a.volume));
    out
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct RiskItem {
    pub code: String,
    /// "high" | "medium" | "low"
    pub severity: String,
    pub message: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub field_id: Option<u64>,
}

/// Факторы риска и ограничения для советника и раздела аналитики.
pub fn risks(state: &State) -> Vec<RiskItem> {
    let mut out = Vec::new();
    for f in &state.fields {
        let y = calc_field(f, 1.0);
        if !y.missing.is_empty() {
            let names: Vec<&str> = y.missing.iter().map(|k| factor_label(k)).collect();
            out.push(RiskItem {
                code: "missing_factor".into(),
                severity: "medium".into(),
                message: format!(
                    "Поле «{}»: нет данных ({}) — принято 1,00, прогноз может быть неточным.",
                    f.name,
                    names.join(", ")
                ),
                field_id: Some(f.id),
            });
        }
        for key in FACTORS {
            if let Some(c) = coefficient(f, key) {
                if c > 0.0 && c < 0.9 {
                    let (severity, note) = if c < 0.7 {
                        ("high", "ниже 0,70 — высокий риск потери урожая")
                    } else {
                        ("medium", "ниже 0,90 — умеренное ограничение")
                    };
                    out.push(RiskItem {
                        code: format!("low_factor_{key}"),
                        severity: severity.into(),
                        message: format!(
                            "Поле «{}»: {} ×{:.2} {}.",
                            f.name,
                            factor_label(key),
                            c,
                            note
                        ),
                        field_id: Some(f.id),
                    });
                }
            }
        }
        let area = f.area.max(0.0);
        if area > 0.0 {
            let weather = f.weather.unwrap_or(1.0);
            let delta = finite_delta(y.y * 0.1 * area);
            if delta > 0.0 {
                out.push(RiskItem {
                    code: "weather_sensitivity".into(),
                    severity: if weather < 0.9 { "high".into() } else { "low".into() },
                    message: format!(
                        "Поле «{}»: изменение погодного коэффициента на ±10% меняет сбор примерно на {:.1} т.",
                        f.name, delta
                    ),
                    field_id: Some(f.id),
                });
            }
        }
        if f.cost == 0.0 && f.fixed_cost == 0.0 && area > 0.0 {
            out.push(RiskItem {
                code: "zero_cost".into(),
                severity: "medium".into(),
                message: format!(
                    "Поле «{}»: издержки не заданы — экономика неполная.",
                    f.name
                ),
                field_id: Some(f.id),
            });
        }
        if f.base > 20.0 || f.area > 100_000.0 {
            out.push(RiskItem {
                code: "extreme_value".into(),
                severity: "high".into(),
                message: format!(
                    "Поле «{}»: экстремальные входные значения — проверьте единицы измерения.",
                    f.name
                ),
                field_id: Some(f.id),
            });
        }
        if let Some(n) = f.ndvi {
            if !(-1.0..=1.0).contains(&n) {
                out.push(RiskItem {
                    code: "ndvi_range".into(),
                    severity: "high".into(),
                    message: format!("Поле «{}»: NDVI вне диапазона −1…1.", f.name),
                    field_id: Some(f.id),
                });
            }
        }
    }
    for issue in validate_state(state) {
        if issue.severity == "error"
            && !matches!(issue.code.as_str(), "ndvi_range" | "extreme_factor")
        {
            out.push(RiskItem {
                code: format!("validation_{}", issue.code),
                severity: "high".into(),
                message: issue.message,
                field_id: issue.field_id,
            });
        }
    }
    out
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct ChartSeries {
    pub field_id: u64,
    pub name: String,
    pub crop: String,
    pub values: Vec<f64>,
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct ForecastChart {
    pub months: Vec<String>,
    pub series: Vec<ChartSeries>,
    pub scenario: ForecastRange,
    pub note: String,
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct ForecastRange {
    pub low: f64,
    pub base: f64,
    pub high: f64,
    pub base_yield: f64,
}

/// Учебная динамика прогноза (мультипликаторы месяцев из прототипа).
pub fn forecast_chart(fields: &[Field]) -> ForecastChart {
    const MONTHS: [&str; 6] = ["Апр", "Май", "Июн", "Июл", "Авг", "Сен"];
    const MULT: [f64; 6] = [0.9, 0.95, 1.0, 1.08, 1.04, 1.0];
    let series = fields
        .iter()
        .take(4)
        .map(|f| ChartSeries {
            field_id: f.id,
            name: f.name.clone(),
            crop: f.crop.clone(),
            values: MULT.iter().map(|m| yield_per_hectare(f, 1.0) * m).collect(),
        })
        .collect();
    let low: f64 = fields.iter().map(|f| calc_field(f, BAD).t).sum();
    let base: f64 = fields.iter().map(|f| calc_field(f, BASE).t).sum();
    let high: f64 = fields.iter().map(|f| calc_field(f, GOOD).t).sum();
    let area: f64 = fields.iter().map(|f| f.area.max(0.0)).sum();
    ForecastChart {
        months: MONTHS.iter().map(|s| s.to_string()).collect(),
        series,
        scenario: ForecastRange {
            low,
            base,
            high,
            base_yield: if area > 0.0 { base / area } else { 0.0 },
        },
        note: "Сценарная модельная динамика, не история наблюдений.".into(),
    }
}

// ===== Задачи =====

pub const MAX_TASK_LEN: usize = 300;

fn next_id(state: &State, seed: u64) -> u64 {
    let max_existing = state.tasks.iter().map(|t| t.id).max().unwrap_or(0);
    let candidate = if seed == 0 { 1 } else { seed };
    candidate.max(max_existing + 1)
}

/// Добавляет задачу; возвращает id или None для пустого текста.
pub fn add_task(state: &mut State, text: &str, seed_id: u64) -> Option<u64> {
    let text = text.trim();
    if text.is_empty() {
        return None;
    }
    let truncated: String = text.chars().take(MAX_TASK_LEN).collect();
    let id = next_id(state, seed_id);
    state.tasks.push(Task {
        id,
        text: truncated,
        done: false,
        field_id: None,
        due: None,
        priority: None,
        checklist_action: None,
    });
    Some(id)
}

pub fn add_task_full(state: &mut State, task: Task, seed_id: u64) -> u64 {
    let id = next_id(state, if task.id == 0 { seed_id } else { task.id });
    state.tasks.push(Task { id, ..task });
    id
}

pub fn toggle_task(state: &mut State, id: u64) -> bool {
    if let Some(t) = state.tasks.iter_mut().find(|t| t.id == id) {
        t.done = !t.done;
        true
    } else {
        false
    }
}

pub fn delete_task(state: &mut State, id: u64) -> bool {
    let before = state.tasks.len();
    state.tasks.retain(|t| t.id != id);
    state.tasks.len() != before
}

pub fn open_tasks(state: &State) -> Vec<&Task> {
    state.tasks.iter().filter(|t| !t.done).collect()
}

pub fn tasks_for_field(state: &State, field_id: u64) -> Vec<&Task> {
    state
        .tasks
        .iter()
        .filter(|t| t.field_id == Some(field_id))
        .collect()
}


// ===== Текстовый отчёт =====

pub fn report_text(state: &State) -> String {
    let mut lines: Vec<String> = Vec::new();
    lines.push("FIDUCE AGRO — отчёт".into());
    lines.push(format!("{}, сезон {}", state.region, state.season));
    lines.push(format!(
        "Данные: {}",
        if state.demo {
            "контрольный пример"
        } else {
            "введённые пользователем"
        }
    ));
    let mut total = 0.0;
    let mut area = 0.0;
    for f in &state.fields {
        let y = calc_field(f, 1.0);
        total += y.t;
        area += f.area.max(0.0);
        lines.push(format!(
            "{}; {}; {} га; {} т/га; {} т; база: {}",
            f.name,
            f.crop,
            fmt_ru(f.area, 2),
            fmt_ru(y.y, 2),
            fmt_ru(y.t, 2),
            f.source
        ));
    }
    let avg = if area > 0.0 { total / area } else { 0.0 };
    lines.push(format!(
        "Всего: {} т; средняя {} т/га",
        fmt_ru(total, 2),
        fmt_ru(avg, 2)
    ));
    let sc = all_scenarios(&state.fields);
    let base = sc
        .iter()
        .find(|(_, k, _)| (*k - 1.0).abs() < 1e-12)
        .map(|(_, _, e)| e.clone())
        .unwrap_or_else(|| crate::core::economics::farm_economics(&state.fields, 1.0));
    lines.push(format!(
        "Выручка {} ₽; затраты {} ₽; разница {} ₽",
        fmt_ru(base.r, 2),
        fmt_ru(base.c, 2),
        fmt_ru(base.p, 2)
    ));
    lines.push(format!(
        "Сценарии: {}",
        sc.iter()
            .map(|(n, _, e)| format!("{} {} т", n, fmt_ru(e.t, 2)))
            .collect::<Vec<_>>()
            .join("; ")
    ));
    for c in three_checks(state) {
        lines.push(format!(
            "{}: {} | ожидание {} | факт {} | {}",
            c.name,
            c.input,
            c.expected,
            c.actual,
            if c.ok {
                "пройдена"
            } else {
                "не пройдена"
            }
        ));
    }
    lines.push(
        "Ограничения: коэффициенты экспертные, отсутствующие факторы = 1, NDVI не подключён.".into(),
    );
    // Дополнительная прозрачность экономики и сценария.
    lines.push(format!(
        "Экономика ({}): рентабельность {}%",
        scenario_name(1.0),
        fmt_ru(base.profitability, 2)
    ));
    lines.join("\n")
}
