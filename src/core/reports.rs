//! Формирование текстового отчёта (совместимо с прототипом).

use crate::core::checks::three_checks;
use crate::core::economics::all_scenarios;
use crate::core::format::fmt_ru;
use crate::core::model::State;
use crate::core::scenarios::scenario_name;
use crate::core::yield_model::calc_field;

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
