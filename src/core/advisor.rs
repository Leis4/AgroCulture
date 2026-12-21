//! Локальный ML-советник: классификация намерения + детерминированные
//! инструменты расчёта. Все числа берутся из Rust-ядра, а не из шаблонов.

use crate::core::analytics::{field_breakdown, risks};
use crate::core::economics::farm_economics;
use crate::core::format::fmt_ru;
use crate::core::ml::{classify, model, Classification};
use crate::core::model::{ChatMsg, Field, State, Task};
use crate::core::scenarios::{BAD, BASE, GOOD};
use crate::core::tasks::{add_task_full, delete_task, open_tasks, toggle_task};
use crate::core::yield_model::{calc_field, factor_label, yield_per_hectare, FACTORS};
use serde::{Deserialize, Serialize};

#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct AdvisorReply {
    pub state: State,
    pub answer: String,
    pub intent: String,
    pub tool: String,
    pub task_added: bool,
    /// Полный результат ML-классификатора (намерение, уверенность, признаки).
    #[serde(default)]
    pub classification: Option<Classification>,
    /// Извлечённые сущности запроса: поле, дата, культура, число.
    #[serde(default)]
    pub entities: Vec<Entity>,
    /// true, если ответ — уточняющий вопрос, а не готовый расчёт.
    #[serde(default)]
    pub clarification: bool,
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct Entity {
    pub kind: String,
    pub value: String,
    pub label: String,
}

const TASK_MAX_HISTORY: usize = 60;

fn now_ms_or_system(now_ms: u64) -> u64 {
    if now_ms > 0 {
        now_ms
    } else {
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_millis() as u64)
            .unwrap_or(0)
    }
}

/// Дни от 1970-01-01 → (год, месяц, день), алгоритм Говарда Хиннанта.
pub fn civil_from_days(days: i64) -> (i64, u32, u32) {
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (if m <= 2 { y + 1 } else { y }, m, d)
}

pub fn days_from_civil(y: i64, m: u32, d: u32) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = y - era * 400;
    let mp = if m > 2 { m as i64 - 3 } else { m as i64 + 9 };
    let doy = (153 * mp + 2) / 5 + d as i64 - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146_097 + doe - 719_468
}

pub fn iso_date_from_ms(now_ms: u64) -> String {
    let days = (now_ms / 86_400_000) as i64;
    let (y, m, d) = civil_from_days(days);
    format!("{:04}-{:02}-{:02}", y, m, d)
}

fn iso_to_display(iso: &str) -> String {
    let parts: Vec<&str> = iso.split('-').collect();
    if parts.len() == 3 {
        format!("{}.{}.{}", parts[2], parts[1], parts[0])
    } else {
        iso.to_string()
    }
}

fn iso_add_days(iso: &str, delta: i64) -> String {
    let parts: Vec<i64> = iso.split('-').filter_map(|p| p.parse().ok()).collect();
    if parts.len() != 3 {
        return iso.to_string();
    }
    let days = days_from_civil(parts[0], parts[1] as u32, parts[2] as u32) + delta;
    let (y, m, d) = civil_from_days(days);
    format!("{:04}-{:02}-{:02}", y, m, d)
}

struct NumToken {
    value: f64,
    end: usize,
}

fn number_tokens(s: &str) -> Vec<NumToken> {
    let bytes = s.as_bytes();
    let mut out = Vec::new();
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i].is_ascii_digit() {
            let start = i;
            while i < bytes.len()
                && (bytes[i].is_ascii_digit() || bytes[i] == b'.' || bytes[i] == b',')
            {
                i += 1;
            }
            let raw: String = s[start..i].chars().filter(|c| *c != '%').collect();
            let normalized = raw.replace(',', ".");
            if let Ok(value) = normalized.parse::<f64>() {
                out.push(NumToken { value, end: i });
            }
        } else {
            i += 1;
        }
    }
    out
}

fn signed_ru(v: f64, digits: usize) -> String {
    if v >= 0.0 {
        format!("+{}", fmt_ru(v, digits))
    } else {
        format!("−{}", fmt_ru(-v, digits))
    }
}

fn number_before_unit(lower: &str, units: &[&str]) -> Option<f64> {
    let bytes = lower.as_bytes();
    for t in number_tokens(lower) {
        let tail = lower[t.end..].trim_start();
        if units.iter().any(|u| tail.starts_with(u)) {
            let _ = bytes;
            return Some(t.value);
        }
    }
    None
}

fn number_after_keyword(lower: &str, keyword: &str) -> Option<f64> {
    let pos = lower.find(keyword)? + keyword.len();
    number_tokens(&lower[pos..]).first().map(|t| t.value)
}

fn percent_value(lower: &str) -> Option<f64> {
    for t in number_tokens(lower) {
        let tail = lower[t.end..].trim_start();
        if tail.starts_with('%') || tail.starts_with("процент") || tail.starts_with("проц")
        {
            return Some(t.value);
        }
    }
    None
}

fn contains_any(hay: &str, needles: &[&str]) -> bool {
    needles.iter().any(|n| hay.contains(n))
}

/// Поиск поля по упоминанию: «поле 2», «второго поля», название поля.
pub fn find_field(state: &State, lower: &str) -> Option<usize> {
    // Поле по названию.
    for (i, f) in state.fields.iter().enumerate() {
        let name = f.name.to_lowercase();
        if !name.is_empty() && lower.contains(&name) {
            return Some(i);
        }
    }
    // «поле N» / «поля N» / «полю N» / «полем N» / «поля №N».
    let words: Vec<&str> = lower
        .split(|c: char| !(c.is_alphanumeric() || c == '№'))
        .filter(|w| !w.is_empty())
        .collect();
    for (i, w) in words.iter().enumerate() {
        if ["поле", "поля", "полю", "полем"]
            .iter()
            .any(|p| w.starts_with(p))
            && i + 1 < words.len()
        {
            if let Ok(n) = words[i + 1].trim_start_matches('№').parse::<u64>() {
                if let Some(pos) = state.fields.iter().position(|f| f.id == n) {
                    return Some(pos);
                }
            }
        }
    }
    // Порядковые: «первого поля», «второе поле» и т.п.
    let ordinals = [
        ("перв", 0usize),
        ("втор", 1),
        ("трет", 2),
        ("четверт", 3),
        ("пят", 4),
    ];
    if lower.contains("пол") {
        for (stem, idx) in ordinals {
            if lower.contains(stem) && idx < state.fields.len() {
                return Some(idx);
            }
        }
    }
    None
}

fn strip_task_prefix(original: &str) -> Option<String> {
    const COMMANDS: [&str; 8] = [
        "запиши",
        "добавь",
        "создай",
        "поставь",
        "запланируй",
        "напомни",
        "записать",
        "добавить",
    ];
    const FILLERS: [&str; 8] = [
        "мне",
        "задачу",
        "дело",
        "работу",
        "напоминание",
        "пожалуйста",
        "новую",
        "новое",
    ];
    let trimmed = original.trim();
    let mut words = trimmed.split_whitespace();
    let first = words.next()?;
    let first_clean = first
        .to_lowercase()
        .trim_matches(|c: char| !c.is_alphabetic())
        .to_string();
    if !COMMANDS.contains(&first_clean.as_str()) {
        return None;
    }
    let mut search_from = trimmed.find(first).map(|i| i + first.len()).unwrap_or(0);
    let mut rest_start = search_from;
    for word in words {
        let low = word.to_lowercase();
        let bare =
            low.trim_matches(|c: char| c == ':' || c == '—' || c == '-' || c == ',' || c == '.');
        let is_filler = bare.is_empty()
            || FILLERS.contains(&bare)
            || matches!(bare, "в" | "список" | "дела" | "работу" | "задачи");
        let pos = trimmed[search_from..].find(word).map(|i| search_from + i);
        if !is_filler {
            if let Some(p) = pos {
                rest_start = p;
            }
            break;
        }
        if let Some(p) = pos {
            search_from = p + word.len();
            rest_start = search_from;
        }
    }
    if rest_start >= trimmed.len() {
        return None;
    }
    let rest = trimmed[rest_start..]
        .trim()
        .trim_start_matches(|c: char| {
            c == ':' || c == '—' || c == '-' || c == ',' || c.is_whitespace()
        })
        .trim();
    if rest.is_empty() {
        None
    } else {
        Some(rest.to_string())
    }
}

fn parse_due_and_priority(
    raw: &str,
    today_iso: &str,
    season: i64,
) -> (String, Option<String>, Option<String>) {
    let mut text = raw.trim().to_string();
    let mut due: Option<String> = None;
    let mut priority: Option<String> = None;
    let lower = text.to_lowercase().replace('ё', "е");

    // Приоритет.
    let priority_words: [(&str, &str); 6] = [
        ("срочно", "high"),
        ("важно", "high"),
        ("высокий приоритет", "high"),
        ("приоритет высокий", "high"),
        ("низкий приоритет", "low"),
        ("приоритет низкий", "low"),
    ];
    let mut remove_spans: Vec<(usize, usize)> = Vec::new();
    for (w, p) in priority_words {
        if let Some(pos) = lower.find(w) {
            priority = Some(p.to_string());
            remove_spans.push((pos, pos + w.len()));
            break;
        }
    }

    // Срок: сегодня / завтра / послезавтра.
    let rel_words: [(&str, i64); 3] = [("послезавтра", 2), ("сегодня", 0), ("завтра", 1)];
    for (w, delta) in rel_words {
        if let Some(pos) = lower.find(w) {
            due = Some(iso_add_days(today_iso, delta));
            remove_spans.push((pos, pos + w.len()));
            break;
        }
    }
    // «через N дней/дня/день».
    if due.is_none() {
        if let Some(pos) = lower.find("через") {
            let tail = &lower[pos + "через".len()..];
            if let Some(tok) = number_tokens(tail).first() {
                let days = tok.value.round() as i64;
                if days >= 0 {
                    due = Some(iso_add_days(today_iso, days));
                    let after_num = tail[tok.end..].trim_start();
                    let unit_len: usize = after_num
                        .chars()
                        .take_while(|c| c.is_alphabetic())
                        .map(|c| c.len_utf8())
                        .sum();
                    remove_spans.push((
                        pos,
                        pos + "через".len()
                            + tok.end
                            + (tail[tok.end..].len() - after_num.len())
                            + unit_len,
                    ));
                }
            }
        }
    }
    // Дата дд.мм[.гггг].
    if due.is_none() {
        let tokens: Vec<&str> = lower.split_whitespace().collect();
        let mut search_from = 0usize;
        for tok in tokens {
            if let Some(rel) = lower[search_from..].find(tok) {
                let start = search_from + rel;
                search_from = start + tok.len();
                let clean = tok.trim_matches(|c: char| !(c.is_ascii_digit() || c == '.'));
                let parts: Vec<&str> = clean.split('.').filter(|p| !p.is_empty()).collect();
                if parts.len() == 2 || parts.len() == 3 {
                    let day = parts[0].parse::<u32>().ok();
                    let month = parts[1].parse::<u32>().ok();
                    let year = if parts.len() == 3 {
                        parts[2]
                            .parse::<i64>()
                            .ok()
                            .map(|y| if y < 100 { 2000 + y } else { y })
                    } else {
                        Some(season)
                    };
                    if let (Some(d), Some(m), Some(y)) = (day, month, year) {
                        if (1..=31).contains(&d)
                            && (1..=12).contains(&m)
                            && (2000..=2100).contains(&y)
                        {
                            due = Some(format!("{:04}-{:02}-{:02}", y, m, d));
                            remove_spans.push((start, start + tok.len()));
                            break;
                        }
                    }
                }
            }
        }
    }

    // Удаляем найденные фрагменты срока/приоритета из текста задачи (с конца).
    remove_spans.sort_by_key(|s| std::cmp::Reverse(s.0));
    for (start, end) in remove_spans {
        if end <= text.len() && text.is_char_boundary(start) && text.is_char_boundary(end) {
            text.replace_range(start..end, " ");
        }
    }
    let cleaned = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .trim_matches(|c: char| c == ',' || c == ':' || c == '-' || c == '—' || c == '.')
        .trim()
        .to_string();
    (cleaned, due, priority)
}

/// Текстовые ответы локального советника (совпадают с прототипом).
pub fn advice_text(state: &State, intent: &str) -> String {
    let t = farm_economics(&state.fields, BASE);
    let bad = farm_economics(&state.fields, BAD);
    let good = farm_economics(&state.fields, GOOD);
    match intent {
        "yield" => format!(
            "Прогноз: {} т с {} га, средняя урожайность {} т/га. Урожайность = базовая × почва × погода × сорт × агротехника; сбор = урожайность × площадь.",
            fmt_ru(t.t, 2),
            fmt_ru(t.a, 2),
            fmt_ru(t.y, 2)
        ),
        "weather" => format!(
            "При неблагоприятном сценарии {} т, базовом {} т, благоприятном {} т. Коэффициенты учебные; проверьте фактические осадки и влажность.",
            fmt_ru(bad.t, 2),
            fmt_ru(t.t, 2),
            fmt_ru(good.t, 2)
        ),
        "soil" => "Уточните влажность и агрохимический анализ почвы перед выбором подкормки. Без измерений нельзя обоснованно назначить дозу удобрений.".into(),
        "money" => format!(
            "Учебная выручка {} ₽, затраты {} ₽, разница {} ₽. Цены и издержки редактируются в полях.",
            fmt_ru(t.r, 2),
            fmt_ru(t.c, 2),
            fmt_ru(t.p, 2)
        ),
        "data" => "Региональные источники и формулы находятся в разделе «Отчёты». Коэффициенты учебные, спутниковая сетка демонстрационная; для точности нужны измерения и калибровка.".into(),
        "list" => {
            let open: Vec<String> = state
                .tasks
                .iter()
                .filter(|t| !t.done)
                .map(|t| format!("• {}", t.text))
                .collect();
            if open.is_empty() {
                "Все задачи выполнены.".into()
            } else {
                open.join("\n")
            }
        }
        _ => "Я локальный помощник по прогнозу, погодным сценариям, почве, экономике и задачам. Напишите, например: «Запиши задачу: проверить влажность поля 2».".into(),
    }
}

fn scenario_from_question(lower: &str) -> f64 {
    if contains_any(lower, &["неблагоприят", "засух", "плох"]) {
        BAD
    } else if contains_any(lower, &["благоприят", "хорош"]) {
        GOOD
    } else {
        BASE
    }
}

fn explain_field(state: &State, idx: usize, lower: &str) -> String {
    let f = &state.fields[idx];
    let scenario = scenario_from_question(lower);
    let b = field_breakdown(f, scenario);
    let mut parts = vec![format!(
        "Поле «{}» ({}): база {} т/га. По шагам: почва ×{}, погода ×{}, сорт ×{}, агротехника ×{}; сценарий «{}» ×{}. Итог: {} т/га, сбор {} т.",
        f.name,
        f.crop,
        fmt_ru(b.base_yield, 2),
        fmt_ru(b.steps[0].effective, 2),
        fmt_ru(b.steps[1].effective, 2),
        fmt_ru(b.steps[2].effective, 2),
        fmt_ru(b.steps[3].effective, 2),
        crate::core::scenarios::scenario_name(scenario),
        fmt_ru(scenario, 2),
        fmt_ru(b.final_yield, 2),
        fmt_ru(b.volume, 2)
    )];
    if scenario == BASE {
        let bad = field_breakdown(f, BAD);
        let good = field_breakdown(f, GOOD);
        parts.push(format!(
            "В неблагоприятном сценарии сбор {} т ({}) против {} т в базовом; в благоприятном — {} т. Разница определяется только сценарным множителем, а не изменением площади или цены.",
            fmt_ru(bad.volume, 2),
            if b.volume > 0.0 {
                format!("{}%", signed_ru((bad.volume / b.volume - 1.0) * 100.0, 1))
            } else {
                "0%".into()
            },
            fmt_ru(b.volume, 2),
            fmt_ru(good.volume, 2)
        ));
    }
    if b.missing.is_empty() {
        parts.push("Отсутствующих коэффициентов нет, но это не подтверждает точность: коэффициенты учебные.".into());
    } else {
        let names: Vec<&str> = b.missing.iter().map(|k| factor_label(k)).collect();
        parts.push(format!(
            "Нет исходных данных: {}. Принято нейтральное значение 1,00 — уточните эти факторы. Остальные данные (цена, издержки) на физическую урожайность не влияют.",
            names.join(", ")
        ));
    }
    parts.join(" ")
}

fn area_change_answer(state: &State, lower: &str) -> Option<String> {
    if !lower.contains("площад") && !contains_any(lower, &["гектар", " га"]) {
        return None;
    }
    let target = number_after_keyword(lower, "до")
        .or_else(|| number_before_unit(lower, &["га", "гектар", "гект"]))?;
    if !target.is_finite() || target < 0.0 {
        return None;
    }
    let idx = find_field(state, lower).unwrap_or(0);
    let f = &state.fields.get(idx)?;
    let mut modified = state.clone();
    modified.fields[idx].area = target;
    let before_field = calc_field(f, BASE);
    let after_field = calc_field(&modified.fields[idx], BASE);
    let before_total = farm_economics(&state.fields, BASE).t;
    let after_total = farm_economics(&modified.fields, BASE).t;
    let mut text = format!(
        "Если изменить площадь поля «{}» с {} га до {} га, урожайность останется {} т/га (площадь не входит в формулу урожайности), а сбор поля составит {} т вместо {} т. По хозяйству: {} т вместо {} т ({}).",
        f.name,
        fmt_ru(f.area, 2),
        fmt_ru(target, 2),
        fmt_ru(after_field.y, 2),
        fmt_ru(after_field.t, 2),
        fmt_ru(before_field.t, 2),
        fmt_ru(after_total, 2),
        fmt_ru(before_total, 2),
        if (after_total - before_total).abs() < 1e-9 {
            "без изменений".to_string()
        } else {
            format!("{} т", signed_ru(after_total - before_total, 2))
        }
    );
    if find_field(state, lower).is_none() && state.fields.len() > 1 {
        text.push_str(" Поле не указано явно — расчёт применён к первому полю; уточните, если имелось в виду другое.");
    }
    Some(text)
}

fn weather_change_answer(state: &State, lower: &str) -> Option<String> {
    if !contains_any(
        lower,
        &["осад", "погод", "засух", "дожд", "коэффициент погод"],
    ) {
        return None;
    }
    if !contains_any(
        lower,
        &[
            "уменьш",
            "сниз",
            "увелич",
            "меньше",
            "больше",
            "рост",
            "при",
            "если",
            "что будет",
            "что произойд",
        ],
    ) {
        return None;
    }
    let pct = percent_value(lower).unwrap_or(10.0).min(100.0);
    let decreasing = contains_any(lower, &["уменьш", "сниз", "меньше", "засух", "дожд"]);
    let increasing = contains_any(lower, &["увелич", "больше", "рост"]);
    let factor = if decreasing && !increasing {
        1.0 - pct / 100.0
    } else if increasing && !decreasing {
        1.0 + pct / 100.0
    } else if decreasing {
        1.0 - pct / 100.0
    } else {
        1.0 + pct / 100.0
    };
    let idx = find_field(state, lower);
    let targets: Vec<&Field> = match idx {
        Some(i) => vec![&state.fields[i]],
        None => state.fields.iter().collect(),
    };
    if targets.is_empty() {
        return None;
    }
    let before: f64 = targets.iter().map(|f| calc_field(f, BASE).t).sum();
    let mut after = 0.0;
    let mut missing_weather = false;
    for f in &targets {
        let w = match f.weather {
            Some(x) if x.is_finite() && x >= 0.0 => x,
            _ => {
                missing_weather = true;
                1.0
            }
        };
        let mut mf = (*f).clone();
        mf.weather = Some(w * factor);
        after += calc_field(&mf, BASE).t;
    }
    let scope = match idx {
        Some(i) => format!("для поля «{}»", state.fields[i].name),
        None => "по хозяйству целиком".into(),
    };
    let pct_text = if factor >= 1.0 {
        format!("+{:.0}%", (factor - 1.0) * 100.0)
    } else {
        format!("−{:.0}%", (1.0 - factor) * 100.0)
    };
    let mut text = format!(
        "Если изменить погодный коэффициент на {} при прочих равных, прогноз сбора {} изменится с {} т до {} т ({} т).",
        pct_text,
        scope,
        fmt_ru(before, 2),
        fmt_ru(after, 2),
        signed_ru(after - before, 2)
    );
    text.push_str(" Погода задаётся коэффициентом; реальные метеоданные не загружаются, сценарные множители 0,80 / 1,00 / 1,15 — учебные.");
    if missing_weather {
        text.push_str(" Данных о погоде не было — принято нейтральное значение 1,00, уточните фактические осадки и влажность.");
    }
    Some(text)
}

fn compare_answer(state: &State) -> String {
    if state.fields.is_empty() {
        return "Нет полей для сравнения.".into();
    }
    let mut parts = Vec::new();
    for f in &state.fields {
        let y = calc_field(f, BASE);
        let e = farm_economics(std::slice::from_ref(f), BASE);
        parts.push(format!(
            "«{}» ({}): {} т/га, сбор {} т, выручка {} ₽, разница {} ₽",
            f.name,
            f.crop,
            fmt_ru(y.y, 2),
            fmt_ru(y.t, 2),
            fmt_ru(e.r, 2),
            fmt_ru(e.p, 2)
        ));
    }
    let total = farm_economics(&state.fields, BASE);
    format!(
        "{}. Итого по хозяйству: {} т, средняя {} т/га, разница {} ₽.",
        parts.join("; "),
        fmt_ru(total.t, 2),
        fmt_ru(total.y, 2),
        fmt_ru(total.p, 2)
    )
}

fn risk_answer(state: &State) -> String {
    let items = risks(state);
    if items.is_empty() {
        return "Явных факторов риска в данных не найдено. Коэффициенты остаются учебными, модель не откалибрована на полевых измерениях — проверьте влажность, агрохимический анализ и фактические осадки.".into();
    }
    let lines: Vec<String> = items
        .iter()
        .take(8)
        .map(|r| format!("• {}", r.message))
        .collect();
    format!(
        "Факторы риска и ограничения:\n{}\nЭто не заменяет агрономическую проверку; модель учебная.",
        lines.join("\n")
    )
}

fn fields_list_answer(state: &State) -> String {
    if state.fields.is_empty() {
        return "Полей пока нет — добавьте поле в разделе «Поля».".into();
    }
    let mut lines = Vec::new();
    for f in &state.fields {
        let y = calc_field(f, BASE);
        let mut line = format!(
            "«{}» ({}): {} га, база {} т/га, прогноз {} т/га = {} т.",
            f.name,
            f.crop,
            fmt_ru(f.area, 2),
            fmt_ru(f.base, 2),
            fmt_ru(y.y, 2),
            fmt_ru(y.t, 2)
        );
        if !y.missing.is_empty() {
            let names: Vec<&str> = y.missing.iter().map(|k| factor_label(k)).collect();
            line.push_str(&format!(
                " Нет данных: {} (принято 1,00).",
                names.join(", ")
            ));
        }
        lines.push(line);
    }
    lines.join("\n")
}

/// Главная точка входа советника. `question` — исходный текст пользователя,
/// `now_ms` — текущее время (0 = системные часы), ответы и задачи возвращаются
/// вместе с новым состоянием.
/// Извлекает сущности запроса для прозрачности ответа: поле, срок, культура,
/// числовые значения с единицами. Используется в UI и в тестах.
pub fn extract_entities(state: &State, question: &str, now_ms: u64) -> Vec<Entity> {
    let now = now_ms_or_system(now_ms);
    let today = iso_date_from_ms(now);
    let lower = question.to_lowercase().replace('ё', "е");
    let mut out = Vec::new();
    if let Some(i) = find_field(state, &lower) {
        let f = &state.fields[i];
        out.push(Entity {
            kind: "field".into(),
            value: f.id.to_string(),
            label: f.name.clone(),
        });
    }
    let (_, due, priority) = parse_due_and_priority(question, &today, state.season);
    if let Some(d) = due {
        out.push(Entity {
            kind: "date".into(),
            value: d.clone(),
            label: iso_to_display(&d),
        });
    }
    if let Some(p) = priority {
        out.push(Entity {
            kind: "priority".into(),
            value: p.clone(),
            label: if p == "high" {
                "высокий".into()
            } else {
                "низкий".into()
            },
        });
    }
    for (needle, label) in [
        ("пшениц", "пшеница"),
        ("подсолнеч", "подсолнечник"),
        ("ячмен", "ячмень"),
        ("кукуруз", "кукуруза"),
        ("озим", "озимые"),
    ] {
        if lower.contains(needle) {
            out.push(Entity {
                kind: "crop".into(),
                value: needle.into(),
                label: label.into(),
            });
            break;
        }
    }
    // Числа с единицами: «12,5 га», «30%», «1000 руб».
    let words: Vec<&str> = lower.split_whitespace().collect();
    for (i, w) in words.iter().enumerate() {
        let cleaned = w.trim_matches(|c: char| !c.is_ascii_digit() && c != ',' && c != '.');
        let Ok(num) = cleaned.replace(',', ".").parse::<f64>() else {
            continue;
        };
        if !num.is_finite() {
            continue;
        }
        let unit = words.get(i + 1).copied().unwrap_or("");
        let kind = if unit.starts_with("га") || unit.starts_with("гектар") {
            Some("area")
        } else if unit.starts_with('%') {
            Some("percent")
        } else if unit.starts_with("руб") || unit.starts_with("тыс") {
            Some("money")
        } else if unit.starts_with("т") && !unit.starts_with("та") && !unit.starts_with("то") {
            Some("tons")
        } else {
            None
        };
        if let Some(kind) = kind {
            out.push(Entity {
                kind: kind.into(),
                value: num.to_string(),
                label: format!("{} {}", cleaned, unit),
            });
        }
    }
    out
}

/// Достаёт номер задачи из фразы («задачу 2», «#2», «задача номер 2»).
fn parse_task_id(lower: &str) -> Option<u64> {
    let words: Vec<&str> = lower
        .split(|c: char| !(c.is_alphanumeric() || c == '#'))
        .filter(|w| !w.is_empty())
        .collect();
    let mut after_marker = false;
    for w in &words {
        let digits: String = w.chars().filter(|c| c.is_ascii_digit()).collect();
        if w.starts_with('#') && !digits.is_empty() {
            return digits.parse().ok();
        }
        if after_marker {
            if let Ok(n) = digits.parse::<u64>() {
                return Some(n);
            }
            if *w == "номер" || *w == "задачу" || *w == "задачи" {
                continue;
            }
            after_marker = false;
        }
        if w.starts_with("задач") {
            after_marker = true;
            if !digits.is_empty() {
                return digits.parse().ok();
            }
        }
    }
    None
}

fn task_line(task: &Task, state: &State) -> String {
    let mut s = format!("#{} {}", task.id, task.text);
    if let Some(d) = &task.due {
        s.push_str(&format!(" · срок {}", iso_to_display(d)));
    }
    if let Some(p) = &task.priority {
        s.push_str(&format!(
            " · {}",
            if p == "high" {
                "высокий приоритет"
            } else {
                "низкий приоритет"
            }
        ));
    }
    if let Some(f) = task
        .field_id
        .and_then(|id| state.fields.iter().find(|f| f.id == id))
    {
        s.push_str(&format!(" · поле «{}»", f.name));
    }
    s
}

fn tasks_list_answer(state: &State) -> String {
    let open = open_tasks(state);
    let done = state.tasks.len() - open.len();
    if state.tasks.is_empty() {
        return "Задач пока нет. Скажите: «Запиши задачу: осмотреть поле 1 завтра».".into();
    }
    if open.is_empty() {
        return format!(
            "Открытых задач нет: все {} выполнены. Можно добавить новую командой «Запиши задачу: …».",
            done
        );
    }
    let mut out = format!("Открытые задачи ({}), выполнено: {}:\n", open.len(), done);
    for (i, t) in open.iter().enumerate() {
        out.push_str(&format!("{}. {}\n", i + 1, task_line(t, state)));
    }
    out.push_str("Отметить выполненной: «Выполни задачу 2». Удалить: «Удали задачу 2».");
    out
}

fn resolve_task_for_command<'a>(
    state: &'a State,
    lower: &str,
    explicit_id: Option<u64>,
) -> Result<&'a Task, String> {
    if let Some(id) = explicit_id {
        return state.tasks.iter().find(|t| t.id == id).ok_or_else(|| {
            format!(
                "Задача №{} не найдена. Откройте «Задачи», чтобы увидеть номера.",
                id
            )
        });
    }
    let open = open_tasks(state);
    if open.len() == 1 {
        return Ok(open[0]);
    }
    if open.is_empty() {
        return Err("Открытых задач нет.".into());
    }
    let mut hint = String::from("Уточните номер задачи, например: «");
    hint.push_str(
        if lower.contains("удал") || lower.contains("убери") || lower.contains("отмен")
        {
            "Удали задачу 2"
        } else {
            "Выполни задачу 2"
        },
    );
    hint.push_str("». Открытые: ");
    hint.push_str(
        &open
            .iter()
            .map(|t| format!("#{} {}", t.id, t.text))
            .collect::<Vec<_>>()
            .join("; "),
    );
    Err(hint)
}

pub fn ask(state: &State, question: &str, now_ms: u64) -> AdvisorReply {
    let now = now_ms_or_system(now_ms);
    let today = iso_date_from_ms(now);
    let q = question.trim();
    let lower = q.to_lowercase().replace('ё', "е");
    let mut working = state.clone();
    let classification = classify(q);
    let mut intent = classification.intent.clone();
    let mut tool = String::from("advice");
    let mut task_added = false;
    let mut clarification = false;
    let mut answer: Option<String> = None;

    // Контекст диалога: короткие продолжения («а если засуха?», «а по второму
    // полю?») классифицируем вместе с предыдущим вопросом пользователя.
    let previous_question = state
        .chat
        .iter()
        .rev()
        .find(|m| m.q.trim().len() >= 6)
        .map(|m| m.q.to_lowercase().replace('ё', "е"));
    let is_follow_up = [
        "а ",
        "и ",
        "а если",
        "а при",
        "а по",
        "а что",
        "тогда",
        "теперь",
        "а какой",
        "а какая",
    ]
    .iter()
    .any(|p| lower.starts_with(p))
        || lower.split_whitespace().count() <= 4;
    let contextual = match (&previous_question, is_follow_up) {
        (Some(prev), true) => {
            // Новый номер поля/культура в текущей фразе важнее старого контекста,
            // но намерение и погодный сценарий берём из пары «прошлое + текущее».
            if find_field(state, &lower).is_some()
                && classification.tokens >= 2
                && !classification.thresholded
            {
                lower.clone()
            } else {
                format!("{prev} {lower}")
            }
        }
        _ => lower.clone(),
    };
    let contextual_classification = if contextual == lower {
        classification.clone()
    } else {
        classify(&contextual)
    };
    if contextual != lower && !contextual_classification.thresholded {
        intent = contextual_classification.intent.clone();
    }

    // 1. Явная команда создать задачу.
    if let Some(raw_rest) = strip_task_prefix(q) {
        let (text, due, priority) = parse_due_and_priority(&raw_rest, &today, state.season);
        let final_text = if text.is_empty() {
            raw_rest.clone()
        } else {
            text
        };
        let field_id = find_field(state, &final_text.to_lowercase().replace('ё', "е"))
            .map(|i| state.fields[i].id);
        let task = Task {
            id: 0,
            text: final_text.clone(),
            done: false,
            field_id,
            due: due.clone(),
            priority: priority.clone(),
        };
        add_task_full(&mut working, task, now.max(1));
        task_added = true;
        intent = "task".into();
        tool = "tasks.add".into();
        let mut a = format!("Записал задачу: {}", final_text);
        if let Some(d) = &due {
            a.push_str(&format!(" (срок: {})", iso_to_display(d)));
        }
        if let Some(p) = &priority {
            a.push_str(&format!(
                " (приоритет: {})",
                if p == "high" {
                    "высокий"
                } else {
                    "низкий"
                }
            ));
        }
        if let Some(fid) = field_id {
            if let Some(f) = state.fields.iter().find(|f| f.id == fid) {
                a.push_str(&format!(" — поле «{}»", f.name));
            }
        }
        answer = Some(a);
    }

    // 1b. Явные команды управления задачами: список, выполнить, удалить.
    if answer.is_none() {
        let word_starts = |prefixes: &[&str]| {
            lower
                .split(|c: char| !c.is_alphabetic())
                .any(|w| prefixes.iter().any(|p| w.starts_with(p)))
        };
        let is_delete =
            word_starts(&["удали", "убери", "сотри", "отмени"]) && lower.contains("задач");
        let is_done = word_starts(&[
            "выполни",
            "заверши",
            "закрой",
            "отметь",
            "сделано",
            "верни",
            "открой",
            "переоткрой",
        ]) && lower.contains("задач");
        let is_list = intent == "list"
            || (word_starts(&["покажи", "список", "перечисли", "выведи", "какие", "что"])
                && (lower.contains("задач") || lower.contains("дел") || lower.contains("напомин")));
        if is_delete || is_done {
            let explicit_id = parse_task_id(&lower);
            match resolve_task_for_command(&working, &lower, explicit_id) {
                Ok(task) => {
                    let id = task.id;
                    let text = task.text.clone();
                    if is_delete {
                        delete_task(&mut working, id);
                        answer = Some(format!("Удалил задачу #{}: {}", id, text));
                        tool = "tasks.delete".into();
                    } else {
                        toggle_task(&mut working, id);
                        let now_done = working
                            .tasks
                            .iter()
                            .find(|t| t.id == id)
                            .map(|t| t.done)
                            .unwrap_or(false);
                        answer = Some(if now_done {
                            format!("Отметил выполненной задачу #{}: {}", id, text)
                        } else {
                            format!("Вернул в работу задачу #{}: {}", id, text)
                        });
                        tool = "tasks.toggle".into();
                    }
                    intent = "task".into();
                }
                Err(message) => {
                    answer = Some(message);
                    intent = "task".into();
                    tool = "tasks.clarify".into();
                    clarification = true;
                }
            }
        } else if is_list {
            answer = Some(tasks_list_answer(&working));
            intent = "list".into();
            tool = "tasks.list".into();
        }
    }

    // 2. Аналитические инструменты (детерминированные, с числами из ядра).
    if answer.is_none() {
        if let Some(a) = area_change_answer(state, &lower) {
            intent = "area_change".into();
            tool = "yield.simulate_area".into();
            answer = Some(a);
        }
    }
    if answer.is_none()
        && (contains_any(&lower, &["почему", "объясни", "откуда"])
            || (contains_any(&lower, &["прогноз", "урожайност", "сбор"])
                && find_field(state, &lower).is_some()
                && !contains_any(&lower, &["сколько", "какой", "какова", "каков"])))
    {
        if let Some(i) = find_field(state, &lower) {
            intent = "explain".into();
            tool = "yield.breakdown".into();
            answer = Some(explain_field(state, i, &lower));
        } else if contains_any(&lower, &["почему", "объясни", "откуда"]) {
            intent = "explain".into();
            tool = "yield.breakdown".into();
            if state.fields.is_empty() {
                answer = Some("Нет полей для объяснения прогноза.".into());
            } else {
                // Объясняем первое поле и предупреждаем о допущении.
                let mut a = explain_field(state, 0, &lower);
                if state.fields.len() > 1 {
                    a.push_str(" Поле не указано явно — показано первое поле; уточните номер поля для точного разбора.");
                }
                answer = Some(a);
            }
        }
    }
    if answer.is_none() {
        if let Some(a) = weather_change_answer(state, &contextual) {
            intent = "weather_change".into();
            tool = "yield.simulate_weather".into();
            answer = Some(a);
        }
    }
    if answer.is_none()
        && contains_any(
            &lower,
            &[
                "риск",
                "проблем",
                "ограничен",
                "слаб",
                "что проверить",
                "фактор риска",
            ],
        )
    {
        intent = "risks".into();
        tool = "analytics.risks".into();
        answer = Some(risk_answer(state));
    }
    if answer.is_none()
        && contains_any(
            &lower,
            &["сравни", "сравнен", "разниц между пол", "какое поле"],
        )
    {
        intent = "compare".into();
        tool = "analytics.compare".into();
        answer = Some(compare_answer(state));
    }
    if answer.is_none()
        && contains_any(
            &lower,
            &[
                "опиши пол",
                "расскажи о пол",
                "какие поля",
                "список пол",
                "покажи поля",
                "данные по пол",
            ],
        )
    {
        intent = "fields".into();
        tool = "fields.summary".into();
        answer = Some(fields_list_answer(state));
    }

    // 3. Если инструменты не сработали — классификация ML-моделью и шаблонный ответ.
    if answer.is_none() {
        let cls = &contextual_classification;
        intent = cls.intent.clone();
        if cls.thresholded || intent == "unknown" {
            let pct = (cls.confidence * 100.0).round() as i64;
            intent = "unknown".into();
            tool = "advisor.clarify".into();
            clarification = true;
            answer = Some(format!(
                "Я локальный помощник Fiduce Agro и не уверен, что понял запрос (уверенность {}%). Уточните, пожалуйста: речь об урожае, экономике, погоде, почве, данных, задачах или списке дел? Например: «Сколько прибыли у первого поля?» или «Запиши задачу: осмотреть поле 1 завтра».",
                pct
            ));
        } else {
            tool = format!("advisor.{}", intent.as_str());
            if intent == "task" {
                tool = "tasks.clarify".into();
                clarification = true;
                answer = Some("Уточните задачу: «Запиши задачу: проверить поле 1 завтра».".into());
            } else if intent == "list" {
                tool = "tasks.list".into();
                answer = Some(tasks_list_answer(&working));
            } else {
                answer = Some(advice_text(&working, &intent));
            }
        }
    }

    let answer = answer.unwrap_or_else(|| advice_text(&working, "unknown"));
    working.chat.push(ChatMsg {
        q: q.to_string(),
        a: answer.clone(),
    });
    let len = working.chat.len();
    if len > TASK_MAX_HISTORY {
        working.chat.drain(0..len - TASK_MAX_HISTORY);
    }
    let entities = extract_entities(state, question, now_ms);
    AdvisorReply {
        state: working,
        answer,
        intent,
        tool,
        task_added,
        classification: Some(classification),
        entities,
        clarification,
    }
}

/// Строка-подсказка о размере модели для интерфейса.
pub fn model_note() -> String {
    format!(
        "Обученный на {} учебных фразах классификатор (логистическая регрессия v2); ответы формируются из расчётов и шаблонов. Не генеративная LLM и не замена агроному.",
        model().samples
    )
}

/// Проверка, что классификатор загружен.
pub fn model_ready() -> bool {
    model().samples > 0
}

/// Суммарная урожайность (используется в тестах).
pub fn total_yield(fields: &[Field]) -> f64 {
    fields
        .iter()
        .map(|f| yield_per_hectare(f, BASE) * f.area.max(0.0))
        .sum()
}

/// Факторы, доступные советнику (для документации).
pub const ADVISOR_FACTORS: [&str; 4] = FACTORS;
