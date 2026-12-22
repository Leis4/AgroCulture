//! Валидация параметров полей и состояния.

use crate::core::model::{Field, State};
use crate::core::yield_model::{factor_label, FACTORS};
use serde::{Deserialize, Serialize};

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct Issue {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub field_id: Option<u64>,
    pub code: String,
    /// "error" — расчёт невозможен/данные некорректны; "warning" — допущение.
    pub severity: String,
    pub message: String,
}

fn push(out: &mut Vec<Issue>, field_id: Option<u64>, code: &str, severity: &str, message: String) {
    out.push(Issue {
        field_id,
        code: code.into(),
        severity: severity.into(),
        message,
    });
}

pub fn validate_field(f: &Field) -> Vec<Issue> {
    let mut out = Vec::new();
    let id = Some(f.id);
    if f.name.trim().is_empty() {
        push(
            &mut out,
            id,
            "empty_name",
            "error",
            format!("Поле {}: не указано название.", f.id),
        );
    }
    if f.crop.trim().is_empty() {
        push(
            &mut out,
            id,
            "empty_crop",
            "error",
            format!("Поле «{}»: не указана культура.", f.name),
        );
    }
    if !f.area.is_finite() || f.area < 0.0 {
        push(
            &mut out,
            id,
            "negative_area",
            "error",
            format!("Поле «{}»: площадь не может быть отрицательной.", f.name),
        );
    } else if f.area == 0.0 {
        push(
            &mut out,
            id,
            "zero_area",
            "warning",
            format!("Поле «{}»: площадь равна 0 — сбор равен 0.", f.name),
        );
    } else if f.area > 100_000.0 {
        push(
            &mut out,
            id,
            "extreme_area",
            "warning",
            format!(
                "Поле «{}»: площадь {:.0} га выглядит экстремальной — проверьте ввод.",
                f.name, f.area
            ),
        );
    }
    if !f.base.is_finite() || f.base < 0.0 {
        push(
            &mut out,
            id,
            "negative_base",
            "error",
            format!(
                "Поле «{}»: базовая урожайность не может быть отрицательной.",
                f.name
            ),
        );
    } else if f.base == 0.0 {
        push(
            &mut out,
            id,
            "zero_base",
            "warning",
            format!(
                "Поле «{}»: базовая урожайность равна 0 — прогноз будет нулевым.",
                f.name
            ),
        );
    } else if f.base > match f.crop.as_str() {
        "Картофель" | "Сахарная свёкла" => 100.0,
        _ => 20.0,
    } {
        push(
            &mut out,
            id,
            "extreme_base",
            "warning",
            format!(
                "Поле «{}»: базовая урожайность {:.2} т/га выглядит экстремальной.",
                f.name, f.base
            ),
        );
    }
    for k in FACTORS {
        let v = match k {
            "soil" => f.soil,
            "weather" => f.weather,
            "seed" => f.seed,
            "tech" => f.tech,
            _ => None,
        };
        match v {
            None => push(
                &mut out,
                id,
                "missing_factor",
                "warning",
                format!(
                    "Поле «{}»: нет данных ({}); принято нейтральное значение 1,00.",
                    f.name,
                    factor_label(k)
                ),
            ),
            Some(x) => {
                if !x.is_finite() || x < 0.0 {
                    push(
                        &mut out,
                        id,
                        "negative_factor",
                        "error",
                        format!(
                            "Поле «{}»: коэффициент «{}» не может быть отрицательным.",
                            f.name,
                            factor_label(k)
                        ),
                    );
                } else if x > 3.0 {
                    push(
                        &mut out,
                        id,
                        "extreme_factor",
                        "error",
                        format!(
                            "Поле «{}»: коэффициент «{}» {:.2} вне допустимого диапазона 0…3.",
                            f.name,
                            factor_label(k),
                            x
                        ),
                    );
                } else if !(0.4..=1.6).contains(&x) {
                    push(&mut out, id, "unusual_factor", "warning", format!("Поле «{}»: коэффициент «{}» {:.2} вне типичного справочного диапазона 0,40…1,60.", f.name, factor_label(k), x));
                }
            }
        }
    }
    if !f.price.is_finite() || f.price < 0.0 {
        push(
            &mut out,
            id,
            "negative_price",
            "error",
            format!("Поле «{}»: цена не может быть отрицательной.", f.name),
        );
    } else if f.price == 0.0 {
        push(
            &mut out,
            id,
            "zero_price",
            "warning",
            format!("Поле «{}»: цена равна 0 — выручка будет нулевой.", f.name),
        );
    } else if f.price > 10_000_000.0 {
        push(
            &mut out,
            id,
            "extreme_price",
            "warning",
            format!(
                "Поле «{}»: цена {:.0} ₽/т выглядит экстремальной.",
                f.name, f.price
            ),
        );
    }
    if !f.cost.is_finite() || f.cost < 0.0 {
        push(
            &mut out,
            id,
            "negative_cost",
            "error",
            format!("Поле «{}»: издержки не могут быть отрицательными.", f.name),
        );
    } else if f.cost == 0.0 && f.fixed_cost == 0.0 {
        push(
            &mut out,
            id,
            "zero_cost",
            "warning",
            format!(
                "Поле «{}»: затраты равны 0 — рентабельность не определена.",
                f.name
            ),
        );
    } else if f.cost > 10_000_000.0 {
        push(
            &mut out,
            id,
            "extreme_cost",
            "warning",
            format!(
                "Поле «{}»: издержки {:.0} ₽/га выглядят экстремальными.",
                f.name, f.cost
            ),
        );
    }
    if !f.fixed_cost.is_finite() || f.fixed_cost < 0.0 {
        push(
            &mut out,
            id,
            "negative_fixed_cost",
            "error",
            format!(
                "Поле «{}»: постоянные затраты не могут быть отрицательными.",
                f.name
            ),
        );
    }
    if let Some(n) = f.ndvi {
        if !n.is_finite() || !(-1.0..=1.0).contains(&n) {
            push(
                &mut out,
                id,
                "ndvi_range",
                "error",
                format!("Поле «{}»: NDVI должен быть в диапазоне −1…1.", f.name),
            );
        }
    }
    if let Some(v) = f.moisture {
        if !v.is_finite() || !(0.0..=200.0).contains(&v) {
            push(
                &mut out,
                id,
                "moisture_range",
                "error",
                format!("Поле «{}»: проверьте влажность (0–200 % НВ).", f.name),
            );
        }
    }
    out
}

pub fn validate_state(s: &State) -> Vec<Issue> {
    let mut out = Vec::new();
    if s.fields.is_empty() {
        push(
            &mut out,
            None,
            "no_fields",
            "error",
            "В хозяйстве нет ни одного поля.".into(),
        );
    }
    if !(2000..=2100).contains(&s.season) {
        push(
            &mut out,
            None,
            "season_range",
            "error",
            "Сезон должен быть в диапазоне 2000…2100.".into(),
        );
    }
    if s.region.trim().is_empty() {
        push(
            &mut out,
            None,
            "empty_region",
            "warning",
            "Не указан регион — региональные ориентиры недоступны.".into(),
        );
    }
    let mut seen = std::collections::BTreeSet::new();
    for f in &s.fields {
        if !seen.insert(f.id) {
            push(
                &mut out,
                Some(f.id),
                "duplicate_id",
                "error",
                format!("Поле «{}»: повторяющийся идентификатор {}.", f.name, f.id),
            );
        }
        out.extend(validate_field(f));
    }
    if s.fields.len() > 50 {
        push(
            &mut out,
            None,
            "too_many_fields",
            "error",
            format!("Слишком много полей: {} (максимум 50).", s.fields.len()),
        );
    }
    for f in &s.fields {
        if f.name.chars().count() > 120 {
            push(
                &mut out,
                Some(f.id),
                "name_too_long",
                "error",
                format!("Поле {}: название длиннее 120 символов.", f.id),
            );
        }
        if f.crop.chars().count() > 80 {
            push(
                &mut out,
                Some(f.id),
                "crop_too_long",
                "error",
                format!("Поле «{}»: название культуры длиннее 80 символов.", f.name),
            );
        }
        if f.source.chars().count() > 200 {
            push(
                &mut out,
                Some(f.id),
                "source_too_long",
                "error",
                format!("Поле «{}»: источник данных длиннее 200 символов.", f.name),
            );
        }
    }
    if s.region.chars().count() > 120 {
        push(
            &mut out,
            None,
            "region_too_long",
            "error",
            "Название региона длиннее 120 символов.".into(),
        );
    }
    if s.tasks.len() > 2000 {
        push(
            &mut out,
            None,
            "too_many_tasks",
            "error",
            format!("Слишком много задач: {} (максимум 2000).", s.tasks.len()),
        );
    }
    for t in &s.tasks {
        if t.text.trim().is_empty() {
            push(
                &mut out,
                None,
                "empty_task",
                "warning",
                "Пустой текст задачи будет проигнорирован.".into(),
            );
        }
        if t.text.chars().count() > 500 {
            push(
                &mut out,
                None,
                "task_too_long",
                "error",
                format!("Задача #{}: текст длиннее 500 символов.", t.id),
            );
        }
    }
    if s.chat.len() > 500 {
        push(
            &mut out,
            None,
            "too_many_messages",
            "error",
            format!(
                "История чата слишком длинная: {} сообщений (максимум 500).",
                s.chat.len()
            ),
        );
    }
    out
}

/// Жёсткая проверка импортируемого состояния (ошибки блокируют импорт).
pub fn validate_import(s: &State) -> Result<(), Vec<Issue>> {
    let errs: Vec<Issue> = validate_state(s)
        .into_iter()
        .filter(|i| i.severity == "error")
        .collect();
    if s.fields.is_empty() {
        return Err(errs);
    }
    for f in &s.fields {
        if !f.area.is_finite() || !f.base.is_finite() || !f.price.is_finite() || !f.cost.is_finite()
        {
            return Err(errs);
        }
    }
    if errs.is_empty() {
        Ok(())
    } else {
        Err(errs)
    }
}
