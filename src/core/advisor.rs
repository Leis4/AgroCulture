//! Локальный ML-советник: классификация намерения + детерминированные
//! инструменты расчёта. Все числа берутся из Rust-ядра, а не из шаблонов.

use crate::core::analytics::{field_breakdown, risks};
use crate::core::economics::{farm_economics, field_economics};
use crate::core::yield_model::fmt_ru;
use crate::core::ml::{classify, model, Classification};
use crate::core::model::{ChatMsg, Field, State, Task};
use crate::core::engine::{BAD, BASE, GOOD};
use crate::core::analytics::{add_task_full, delete_task, open_tasks, toggle_task};
use crate::core::yield_model::{calc_field, coefficient, factor_label, yield_per_hectare, FACTORS};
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
    /// Источник ответа: None/ядро — мгновенный расчёт, "llm" — локальная LLM.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<String>,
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

/// Два знака после запятой без отбрасывания нуля (для коэффициентов и ставок).
fn fmt2(v: f64) -> String {
    if !v.is_finite() {
        return "0,00".into();
    }
    let s = format!("{:.2}", v);
    s.replace('.', ",")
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

fn crop_aliases(crop_lower: &str) -> Vec<&'static str> {
    if crop_lower.contains("пшениц") {
        vec!["пшениц", "пшен", "озим"]
    } else if crop_lower.contains("подсолн") {
        vec!["подсолн", "подсолнух"]
    } else if crop_lower.contains("ячмен") {
        vec!["ячмен", "ячм"]
    } else if crop_lower.contains("кукуруз") {
        vec!["кукуруз"]
    } else if crop_lower.contains("рапс") {
        vec!["рапс"]
    } else {
        vec![]
    }
}

fn crop_mentioned(crop: &str, lower: &str) -> bool {
    let crop_lower = crop.to_lowercase().replace('ё', "е");
    let aliases = crop_aliases(&crop_lower);
    if !aliases.is_empty() {
        return aliases.iter().any(|a| lower.contains(a));
    }
    let first = crop_lower.split_whitespace().next().unwrap_or("");
    let stem: String = first.chars().take(5).collect();
    stem.chars().count() >= 4 && lower.contains(&stem)
}

/// Поиск поля по упоминанию: «поле 2», «второго поля», название поля
/// (включая падежные формы вроде «северному полю») или культура («пшеница»).
pub fn find_field(state: &State, lower: &str) -> Option<usize> {
    // 1. Поле по точному названию.
    let mut name_exact = Vec::new();
    for (i, f) in state.fields.iter().enumerate() {
        let name = f.name.to_lowercase().replace('ё', "е");
        if !name.is_empty() && lower.contains(&name) {
            name_exact.push(i);
        }
    }
    if !name_exact.is_empty() {
        return Some(name_exact[0]);
    }
    // 2. «поле N» / «поля N» / «полю N» / «полем N» / «поля №N».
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
    // 3. Порядковые: «первого поля», «второе поле» и т.п.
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
    // 4. Падежные формы названия поля: «северному», «южного» и т.п.
    let mut name_forms = Vec::new();
    for (i, f) in state.fields.iter().enumerate() {
        let name = f.name.to_lowercase().replace('ё', "е");
        for token in name
            .split(|c: char| !c.is_alphabetic() && !c.is_ascii_digit())
            .filter(|t| !t.is_empty())
        {
            if token.chars().count() < 4
                || matches!(token, "поле" | "поля" | "полю" | "полем" | "участок" | "номер")
            {
                continue;
            }
            let mut chars: Vec<char> = token.chars().collect();
            // У прилагательных в названии поля («Южное поле») при склонении
            // выпадает гласная: «южным», «южного». Отбрасываем окончание -ое/-ая/-ее/-ые.
            let ends_adjective = token.ends_with("ое")
                || token.ends_with("ая")
                || token.ends_with("яя")
                || token.ends_with("ее")
                || token.ends_with("ые")
                || token.ends_with("ие")
                || token.ends_with("ый")
                || token.ends_with("ий")
                || token.ends_with("ой");
            if ends_adjective && chars.len() > 4 {
                chars.truncate(chars.len() - 2);
            }
            let stem: String = chars.iter().take(4).collect();
            if stem.chars().count() >= 3 && lower.contains(&stem) {
                name_forms.push(i);
                break;
            }
        }
    }
    if name_forms.len() == 1 {
        return Some(name_forms[0]);
    }
    // 5. Упоминание культуры (единственное совпадение; иначе неоднозначно).
    let crop_matches: Vec<usize> = state
        .fields
        .iter()
        .enumerate()
        .filter(|(_, f)| crop_mentioned(&f.crop, lower))
        .map(|(i, _)| i)
        .collect();
    if crop_matches.len() == 1 {
        return Some(crop_matches[0]);
    }
    None
}

/// Расстояние Левенштейна не больше 1 (для устойчивости к опечаткам в командах).
fn edit_distance_le1(a: &str, b: &str) -> bool {
    let a: Vec<char> = a.chars().collect();
    let b: Vec<char> = b.chars().collect();
    if a.len().abs_diff(b.len()) > 1 {
        return false;
    }
    if a.len() == b.len() {
        return a.iter().zip(&b).filter(|(x, y)| x != y).count() <= 1;
    }
    let (short, long) = if a.len() < b.len() { (&a, &b) } else { (&b, &a) };
    let mut i = 0;
    let mut j = 0;
    let mut skipped = false;
    while i < short.len() && j < long.len() {
        if short[i] == long[j] {
            i += 1;
            j += 1;
        } else if skipped {
            return false;
        } else {
            skipped = true;
            j += 1;
        }
    }
    true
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
    // Опечатку в команде принимаем только рядом с явным маркером задачи
    // («зпиши задачу …», «напмни завтра …»), иначе «напиши стихотворение»
    // ошибочно превращалось бы в задачу.
    let word_list: Vec<&str> = words.collect();
    let has_task_marker = word_list.iter().take(3).any(|w| {
        let bare = w
            .to_lowercase()
            .trim_matches(|c: char| !c.is_alphabetic())
            .to_string();
        matches!(
            bare.as_str(),
            "задачу" | "задача" | "задачи" | "задач" | "дело" | "дела" | "работу" | "напоминание"
        )
    });
    let typo_command = first_clean.chars().count() >= 5
        && COMMANDS
            .iter()
            .any(|c| edit_distance_le1(&first_clean, c));
    let is_command = COMMANDS.contains(&first_clean.as_str())
        || (typo_command && (has_task_marker || first_clean.starts_with("напом") || first_clean.starts_with("напм")));
    if !is_command {
        return None;
    }
    let mut search_from = trimmed.find(first).map(|i| i + first.len()).unwrap_or(0);
    let mut rest_start = search_from;
    for word in word_list {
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
    // «через N дней/дня/неделю/месяц» (цифрами или словами: «через три дня»).
    if due.is_none() {
        if let Some(pos) = lower.find("через") {
            let clen = "через".len();
            let tail_raw = &lower[pos + clen..];
            let lead_ws = tail_raw.len() - tail_raw.trim_start().len();
            let tail = tail_raw.trim_start();
            let (amount, num_len): (i64, usize) = if tail
                .chars()
                .next()
                .map(|c| c.is_ascii_digit())
                .unwrap_or(false)
            {
                match number_tokens(tail).first() {
                    Some(tok) => (tok.value.round() as i64, tok.end),
                    None => (-1, 0),
                }
            } else {
                let word: String = tail.chars().take_while(|c| c.is_alphabetic()).collect();
                let word_len = word.len();
                let numeric = match word.as_str() {
                    "один" | "одну" | "одна" => Some(1),
                    "два" | "две" | "пару" => Some(2),
                    "три" => Some(3),
                    "четыре" => Some(4),
                    "пять" => Some(5),
                    "шесть" => Some(6),
                    "семь" => Some(7),
                    "восемь" => Some(8),
                    "девять" => Some(9),
                    "десять" => Some(10),
                    _ => None,
                };
                match numeric {
                    Some(n) => (n, word_len),
                    // «через неделю» = через 1 неделю (слово-единица без числа).
                    None if !word.is_empty() => (1, 0),
                    None => (-1, 0),
                }
            };
            if amount > 0 {
                let after_num_raw = &tail[num_len..];
                let ws2 = after_num_raw.len() - after_num_raw.trim_start().len();
                let after = after_num_raw.trim_start();
                let unit: String = after.chars().take_while(|c| c.is_alphabetic()).collect();
                let unit_len = unit.len();
                let days = if unit.starts_with("недел") {
                    amount * 7
                } else if unit.starts_with("месяц") {
                    amount * 30
                } else if unit.starts_with("дн") || unit.starts_with("ден") {
                    amount
                } else {
                    -1
                };
                if days >= 0 && unit_len > 0 {
                    due = Some(iso_add_days(today_iso, days));
                    let end = pos + clen + lead_ws + num_len + ws2 + unit_len;
                    remove_spans.push((pos, end));
                }
            }
        }
    }
    // Ближайший день недели: «на пятницу», «в среду», «до понедельника».
    if due.is_none() {
        let weekdays: [(&str, i64); 7] = [
            ("понедельник", 0),
            ("вторник", 1),
            ("сред", 2),
            ("четверг", 3),
            ("пятниц", 4),
            ("суббот", 5),
            ("воскресен", 6),
        ];
        for (stem, wd) in weekdays {
            if let Some(pos) = lower.find(stem) {
                let before = lower[..pos].trim_end();
                let has_prep = ["на", "во", "в", "к", "до"]
                    .iter()
                    .any(|p| before == *p || before.ends_with(&format!(" {p}")));
                if !has_prep {
                    continue;
                }
                let y = today_iso.get(0..4).and_then(|s| s.parse::<i64>().ok()).unwrap_or(season);
                let m = today_iso.get(5..7).and_then(|s| s.parse::<u32>().ok()).unwrap_or(1);
                let d = today_iso.get(8..10).and_then(|s| s.parse::<u32>().ok()).unwrap_or(1);
                let today_wd = (days_from_civil(y, m, d) + 3).rem_euclid(7);
                let delta = (wd - today_wd).rem_euclid(7);
                due = Some(iso_add_days(today_iso, delta));
                let word_len: usize = lower[pos..]
                    .chars()
                    .take_while(|c| c.is_alphabetic())
                    .map(|c| c.len_utf8())
                    .sum();
                let mut start = pos;
                let before_raw = &lower[..pos];
                for prep in ["на ", "во ", "в ", "к ", "до "] {
                    if before_raw.ends_with(prep) {
                        start = pos - prep.len();
                        break;
                    }
                }
                remove_spans.push((start, pos + word_len));
                break;
            }
        }
    }
    // Дата «25 декабря», «1 мая» (день + месяц словом), год — ближайший будущий.
    if due.is_none() {
        let months: [(&str, u32); 13] = [
            ("январ", 1),
            ("феврал", 2),
            ("март", 3),
            ("апрел", 4),
            ("май", 5),
            ("мая", 5),
            ("июн", 6),
            ("июл", 7),
            ("август", 8),
            ("сентябр", 9),
            ("октябр", 10),
            ("ноябр", 11),
            ("декабр", 12),
        ];
        let mut spans: Vec<(usize, usize, String)> = Vec::new();
        let mut cursor = 0usize;
        for tok in lower.split_whitespace() {
            if let Some(rel) = lower[cursor..].find(tok) {
                let start = cursor + rel;
                let end = start + tok.len();
                spans.push((start, end, tok.to_string()));
                cursor = end;
            }
        }
        for pair in spans.windows(2) {
            let day_raw = &pair[0].2;
            if day_raw.is_empty() || !day_raw.chars().all(|c| c.is_ascii_digit()) {
                continue;
            }
            let Ok(day) = day_raw.parse::<u32>() else { continue };
            if !(1..=31).contains(&day) {
                continue;
            }
            let month_tok = pair[1]
                .2
                .trim_matches(|c: char| !c.is_alphabetic());
            if let Some((_, month)) = months
                .iter()
                .find(|(stem, _)| month_tok == *stem || month_tok.starts_with(stem))
            {
                let y0 = today_iso.get(0..4).and_then(|s| s.parse::<i64>().ok()).unwrap_or(season);
                let mut y = y0;
                let candidate = format!("{:04}-{:02}-{:02}", y, month, day);
                if candidate.as_str() < today_iso {
                    y += 1;
                }
                due = Some(format!("{:04}-{:02}-{:02}", y, month, day));
                let mut start = pair[0].0;
                if lower[..start].ends_with("до ") {
                    start -= "до ".len();
                } else if lower[..start].ends_with("к ") {
                    start -= "к ".len();
                }
                remove_spans.push((start, pair[1].1));
                break;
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
        "yield" => yield_advice(state),
        "risks" => risk_answer(state),
        "weather" => format!(
            "При неблагоприятном сценарии {} т, базовом {} т, благоприятном {} т. Проверьте фактические осадки и влажность почвы.",
            fmt_ru(bad.t, 2),
            fmt_ru(t.t, 2),
            fmt_ru(good.t, 2)
        ),
        "soil" => "Уточните влажность и агрохимический анализ почвы перед выбором подкормки. Без измерений нельзя обоснованно назначить дозу удобрений.".into(),
        "money" => profit_advice(state),
        "data" => "Источники, допущения и формулы находятся в разделах «Формулы и источники» и «Отчёты». Коэффициенты справочные, спутниковая сетка модельная; для точности нужны измерения и калибровка.".into(),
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

/// Детерминированный разбор урожайности: сценарии, ограничители и потенциал.
fn yield_advice(state: &State) -> String {
    if state.fields.is_empty() {
        return "Добавьте хотя бы одно поле, чтобы рассчитать урожайность.".into();
    }
    let base = farm_economics(&state.fields, BASE);
    let bad = farm_economics(&state.fields, BAD);
    let good = farm_economics(&state.fields, GOOD);
    let pct = |v: f64| if base.t > 0.0 { (v / base.t - 1.0) * 100.0 } else { 0.0 };
    let mut lines = vec![
        format!(
            "Прогноз урожая: {} т с {} га, средняя урожайность {} т/га.",
            fmt_ru(base.t, 1),
            fmt_ru(base.a, 1),
            fmt_ru(base.y, 2)
        ),
        format!(
            "Сценарии: неблагоприятный {} т ({}%), благоприятный {} т ({}%).",
            fmt_ru(bad.t, 1),
            signed_ru(pct(bad.t), 0),
            fmt_ru(good.t, 1),
            signed_ru(pct(good.t), 0)
        ),
    ];
    let mut potential = 0.0;
    for f in &state.fields {
        let y = calc_field(f, BASE);
        let mut coef_parts = Vec::new();
        let mut missing = Vec::new();
        for key in FACTORS {
            match coefficient(f, key) {
                Some(c) => coef_parts.push(format!("{} ×{}", factor_label(key), fmt2(c))),
                None => {
                    coef_parts.push(format!("{} ×1,00", factor_label(key)));
                    missing.push(factor_label(key));
                }
            }
        }
        let mut line = format!(
            "Поле «{}» ({}): {} т/га, сбор {} т; коэффициенты: {}.",
            f.name,
            f.crop,
            fmt_ru(y.y, 2),
            fmt_ru(y.t, 1),
            coef_parts.join(", ")
        );
        if !missing.is_empty() {
            line.push_str(&format!(" Нет данных: {} (принято 1,00).", missing.join(", ")));
        }
        let limit = FACTORS
            .iter()
            .filter_map(|&key| {
                coefficient(f, key)
                    .filter(|c| *c > 0.0 && *c < 0.9999)
                    .map(|c| (key, c))
            })
            .min_by(|a, b| a.1.total_cmp(&b.1));
        if let Some((key, c)) = limit {
            let mut trial = f.clone();
            set_factor(&mut trial, key, 1.0);
            let y2 = calc_field(&trial, BASE);
            let gain = (y2.t - y.t).max(0.0);
            if gain > 0.0 {
                potential += gain;
                line.push_str(&format!(
                    " Главный резерв — {} ×{}: поднять до 1,00 → +{} т (сбор {} т).",
                    factor_label(key),
                    fmt2(c),
                    fmt_ru(gain, 1),
                    fmt_ru(y2.t, 1)
                ));
            }
        } else if missing.is_empty() {
            line.push_str(
                " Все коэффициенты 1,00 — рост возможен через сорт и агротехнологии после полевой проверки.",
            );
        }
        lines.push(line);
    }
    if potential > 0.0 {
        lines.push(format!(
            "Потенциал при подтягивании главного ограничителя по каждому полю — +{} т с {} га.",
            fmt_ru(potential, 1),
            fmt_ru(base.a, 1)
        ));
    }
    lines.push(
        "Что сделать: 1) проверить влажность и агрохимический анализ почвы; 2) скорректировать главный ограничитель на проблемном поле; 3) сравнить фактические данные с прогнозом после уборки.".into(),
    );
    lines.join("\n")
}

fn set_factor(f: &mut Field, key: &str, value: f64) {
    match key {
        "soil" => f.soil = Some(value),
        "weather" => f.weather = Some(value),
        "seed" => f.seed = Some(value),
        "tech" => f.tech = Some(value),
        _ => {}
    }
}

/// Детерминированный разбор прибыльности с количественными рычагами.
fn profit_advice(state: &State) -> String {
    let e = farm_economics(&state.fields, BASE);
    if state.fields.is_empty() {
        return "Добавьте хотя бы одно поле, чтобы рассчитать прибыльность.".into();
    }
    let margin = if e.r > 0.0 { e.p / e.r * 100.0 } else { 0.0 };
    let yield_gain = e.r * 0.10;
    let cost_gain = e.c * 0.10;
    let price_gain = e.r * 0.05;
    let best = state
        .fields
        .iter()
        .map(|f| (f, field_economics(f, BASE)))
        .max_by(|a, b| a.1.profit.partial_cmp(&b.1.profit).unwrap_or(std::cmp::Ordering::Equal));
    let worst = state
        .fields
        .iter()
        .map(|f| (f, field_economics(f, BASE)))
        .min_by(|a, b| a.1.profit.partial_cmp(&b.1.profit).unwrap_or(std::cmp::Ordering::Equal));
    let mut lines = vec![
        format!(
            "Прибыль хозяйства {} ₽: выручка {} ₽, затраты {} ₽, рентабельность к затратам {:.1}%, доля прибыли в выручке {:.1}%.",
            fmt_ru(e.p, 0),
            fmt_ru(e.r, 0),
            fmt_ru(e.c, 0),
            if e.c > 0.0 { e.p / e.c * 100.0 } else { 0.0 },
            margin
        ),
        "Что даёт наибольший эффект при прочих равных (сценарная оценка, не гарантия):".into(),
        format!(
            "1) Снизить затраты на 10% → +{} ₽ прибыли до налогообложения.",
            fmt_ru(cost_gain, 0)
        ),
        format!(
            "2) Повысить урожайность на 10% за счёт почвы, питания и влагообеспечения → +{} ₽ выручки.",
            fmt_ru(yield_gain, 0)
        ),
        format!(
            "3) Повысить цену реализации на 5% (качество, сроки, каналы сбыта) → +{} ₽ выручки.",
            fmt_ru(price_gain, 0)
        ),
    ];
    if let Some((f, fe)) = best {
        lines.push(format!(
            "Лучшее поле по прибыли — «{}» ({}): {} ₽, рентабельность {:.1}%. Сохраните агротехнику и масштабируйте удачные решения.",
            f.name, f.crop, fmt_ru(fe.profit, 0), fe.profitability
        ));
    }
    if let Some((f, fe)) = worst {
        lines.push(format!(
            "Зона внимания — «{}» ({}): {} ₽, рентабельность {:.1}%. Сначала проверьте затраты на 1 га, цену и отдачу от подкормки/защиты растений.",
            f.name, f.crop, fmt_ru(fe.profit, 0), fe.profitability
        ));
    }
    lines.push(
        "Порядок действий: 1) подтвердить цены и издержки по каждому полю; 2) снизить переменные затраты там, где отдача ниже затрат; 3) вкладываться в урожайность только после анализа почвы и влаги; 4) оценить риски по сценарию «неблагоприятный».".into(),
    );
    lines.join("\n")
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
        fmt2(b.base_yield),
        fmt2(b.steps[0].effective),
        fmt2(b.steps[1].effective),
        fmt2(b.steps[2].effective),
        fmt2(b.steps[3].effective),
        crate::core::engine::scenario_name(scenario),
        fmt2(scenario),
        fmt2(b.final_yield),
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
        parts.push("Отсутствующих коэффициентов нет, но это не подтверждает точность: коэффициенты требуют калибровки.".into());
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
    // «Затраты на 1 га» или «цена за гектар» — это экономика, а не изменение площади.
    if contains_any(
        lower,
        &["затрат", "издержк", "себестоимост", "выручк", "прибыл", "цен", "доход", "расход"],
    ) && !lower.contains("площад")
    {
        return None;
    }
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
    // Численный сценарий только при явном изменении/проценте. Общие вопросы
    // «что будет при засухе» должны получать обычный погодный ответ.
    let explicit_change = contains_any(
        lower,
        &[
            "уменьш",
            "сниз",
            "увелич",
            "подними",
            "поднять",
            "меньше на",
            "больше на",
            "рост на",
            "лучше",
            "хуже",
        ],
    );
    let pct_raw = percent_value(lower);
    if !explicit_change && pct_raw.is_none() {
        return None;
    }
    let pct = pct_raw.unwrap_or(10.0).min(100.0);
    let decreasing = contains_any(lower, &["уменьш", "сниз", "меньше", "засух", "дожд", "хуже"]);
    let increasing = contains_any(lower, &["увелич", "больше", "рост", "лучше"]);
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
    text.push_str(" Погода задаётся коэффициентом; реальные метеоданные не загружаются, пять сценарных множителей 0,65 / 0,80 / 1,00 / 1,15 / 1,30 — для проверки чувствительности плана. Важно: погодный коэффициент и сценарный множитель — два разных рычага; не суммируйте их как независимые потери, иначе получится двойной счёт.");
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

fn severity_rank(s: &str) -> u8 {
    match s {
        "high" => 2,
        "medium" => 1,
        _ => 0,
    }
}

fn severity_label(s: &str) -> &'static str {
    match s {
        "high" => "высокий",
        "medium" => "средний",
        _ => "низкий",
    }
}

fn risk_answer(state: &State) -> String {
    let items = risks(state);
    let e = farm_economics(&state.fields, BASE);
    let bad = farm_economics(&state.fields, BAD);
    let loss = (e.p - bad.p).max(0.0);
    let rev_loss = (e.r - bad.r).max(0.0);
    let high = items.iter().filter(|r| r.severity == "high").count();
    if items.is_empty() {
        return format!(
            "Оценка риска: явных факторов риска в данных не найдено. При неблагоприятном сценарии прибыль {} ₽ вместо {} ₽ (разница {} ₽). Что сделать: проверьте влажность, агрохимический анализ и фактические осадки.",
            fmt_ru(bad.p, 0),
            fmt_ru(e.p, 0),
            fmt_ru(loss, 0)
        );
    }
    let mut lines = vec![format!(
        "Оценка риска: найдено ограничений: {} (высоких: {}). При неблагоприятном сценарии прибыль {} ₽ вместо {} ₽ (минус {} ₽), выручка ниже на {} ₽.",
        items.len(),
        high,
        fmt_ru(bad.p, 0),
        fmt_ru(e.p, 0),
        fmt_ru(loss, 0),
        fmt_ru(rev_loss, 0)
    )];
    let mut ordered = items.clone();
    ordered.sort_by(|a, b| {
        severity_rank(&b.severity)
            .cmp(&severity_rank(&a.severity))
            .then_with(|| a.code.cmp(&b.code))
    });
    for r in ordered.iter().take(6) {
        lines.push(format!("• [{}] {}", severity_label(&r.severity), r.message));
    }
    lines.push(
        "Что сделать: 1) закрыть высокие риски — внести недостающие данные и проверить коэффициенты; 2) сверить влажность, агрохимический анализ и фактические осадки; 3) пересчитать сценарий после обновления данных. Коэффициенты требуют калибровки по полевым измерениям. Это не заменяет агрономическую проверку.".into(),
    );
    lines.join("\n")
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

fn field_yield_answer(state: &State, idx: usize) -> String {
    let f = &state.fields[idx];
    let y = calc_field(f, BASE);
    let mut out = format!(
        "Поле «{}» ({}): урожайность {} т/га, сбор {} т с {} га (база {} т/га).",
        f.name,
        f.crop,
        fmt_ru(y.y, 2),
        fmt_ru(y.t, 2),
        fmt_ru(f.area, 2),
        fmt_ru(f.base, 2)
    );
    if !y.missing.is_empty() {
        let names: Vec<&str> = y.missing.iter().map(|k| factor_label(k)).collect();
        out.push_str(&format!(
            " Нет данных: {} — принято нейтральное значение 1,00.",
            names.join(", ")
        ));
    }
    out
}

fn field_money_answer(state: &State, idx: usize) -> String {
    let f = &state.fields[idx];
    let y = calc_field(f, BASE);
    let e = field_economics(f, BASE);
    format!(
        "Поле «{}» ({}): сбор {} т; выручка {} ₽, затраты {} ₽, разница {} ₽ (цена {} ₽/т, издержки {} ₽/га, площадь {} га).",
        f.name,
        f.crop,
        fmt_ru(y.t, 2),
        fmt_ru(e.revenue, 2),
        fmt_ru(e.cost, 2),
        fmt_ru(e.profit, 2),
        fmt_ru(f.price, 2),
        fmt_ru(f.cost, 2),
        fmt_ru(f.area, 2)
    )
}

/// Короткий запрос без предметного содержания («сколько?», «какой?»):
/// советник должен задать уточняющий вопрос, а не угадывать намерение.
fn is_underspecified(lower: &str) -> bool {
    let tokens: Vec<&str> = lower
        .split(|c: char| !c.is_alphabetic())
        .filter(|w| !w.is_empty())
        .collect();
    let stop = [
        "пожалуйста", "скажи", "подскажи", "мне", "а", "ну", "вот", "это", "по", "на",
        "в", "и", "с", "ли", "же", "бы", "то", "у", "меня", "нам", "надо", "нужно",
        "можно", "сколько", "какой", "какая", "какие", "каков", "какова", "что", "где",
        "когда", "почему", "зачем", "как", "чего", "чей", "чья",
    ];
    let content = tokens.iter().filter(|w| !stop.contains(w)).count();
    content == 0
}

/// Есть ли в запросе признаки списка задач/плана (а не просто слово «сделать»).
fn looks_like_task_list(lower: &str) -> bool {
    let tokens: Vec<&str> = lower
        .split(|c: char| !c.is_alphabetic())
        .filter(|w| !w.is_empty())
        .collect();
    let mentions = tokens.iter().any(|w| {
        w.starts_with("задач")
            || matches!(*w, "дела" | "дело" | "дел" | "планах" | "плане" | "планы")
            || w.starts_with("напомин")
    });
    mentions
        || contains_any(
            lower,
            &["осталось", "невыполн", "открыт", "активн", "текущ", "в планах", "в плане"],
        )
}

fn weather_context(lower: &str) -> bool {
    contains_any(
        lower,
        &[
            "урожа", "урожай", "сбор", "посев", "поле", "поля", "полю", "полем", "сезон",
            "озимы", "пшениц", "подсолн", "сценари", "коэффициент погод", "коэф",
        ],
    )
}

/// Вопрос о погоде вне агроконтекста («какая погода на Марсе») — не наша задача.
fn weather_out_of_domain(lower: &str) -> bool {
    if contains_any(lower, &["марс", "париж", "лондон", "токио", "нью-йорк", "бангкок"]) {
        return true;
    }
    contains_any(
        lower,
        &[
            "какая погода",
            "погода на",
            "погода в",
            "прогноз погоды",
            "будет ли дождь",
            "будет дождь",
            "нужен зонт",
        ],
    ) && !weather_context(lower)
}

/// Аккуратный доменный фолбэк, когда компактный классификатор не уверен:
/// только по явным предметным словам, без догадок о посторонних темах.
fn domain_intent_fallback(lower: &str) -> Option<&'static str> {
    let meta = contains_any(
        lower,
        &[
            "источник", "методик", "допущен", "коэффициент", "цифр", "модел", "точность",
            "можно ли верить", "стоит ли верить", "верить ли", "верить этим", "верить коэф",
            "доверять", "надёжн", "надежн", "данные", "данных", "расчет", "расчёт",
        ],
    );
    if meta {
        return Some("data");
    }
    if contains_any(
        lower,
        &[
            "погод", "дожд", "ливн", "засух", "мороз", "холод", "жар", "осадк", "климат",
            "весн", "ливень", "сценар",
        ],
    ) && weather_context(lower)
    {
        return Some("weather");
    }
    if contains_any(
        lower,
        &[
            "прибыл", "выручк", "затрат", "издержк", "доход", "расход", "рентабель",
            "окуп", "деньг", "заработ", "финанс", "себестоимост", "маржа", "экономик",
        ],
    ) {
        return Some("money");
    }
    if contains_any(
        lower,
        &[
            "почв", "грунт", "плодород", "удобрен", "азот", "фосфор", "калий", "кислот",
            "извест", "гумус", "агрохим",
        ],
    ) {
        return Some("soil");
    }
    if contains_any(
        lower,
        &[
            "урожа", "урожай", "сбор", "валов", "валовк", "намолот", "тонн", "зерн",
            "урожайност",
        ],
    ) {
        return Some("yield");
    }
    None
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

/// Есть ли в части составного запроса самостоятельное предметное намерение.
fn clause_has_cue(clause: &str) -> bool {
    let l = clause.trim().to_lowercase().replace('ё', "е");
    if l.split_whitespace().count() < 2 {
        return false;
    }
    let starts_command = [
        "запиши", "добавь", "создай", "поставь", "запланируй", "напомни", "зпиши", "дабавь",
        "напмни", "покажи", "выведи", "перечисли", "посчитай", "рассчитай", "сравни", "объясни",
    ]
    .iter()
    .any(|c| l.starts_with(c));
    starts_command
        || contains_any(
            &l,
            &[
                "задач", "напомин", "дел", "урожа", "урожай", "сбор", "валов", "тонн",
                "прибыл", "выручк", "затрат", "издержк", "рентабель", "деньг", "погод",
                "засух", "дожд", "почв", "удобрен", "риск", "сравн", "источник", "коэффициент",
            ],
        )
}

/// Делит составной запрос на два самостоятельных намерения. Разделитель «и»
/// принимается только если обе части содержат предметные слова, поэтому
/// «пшеница и подсолнечник» или «запиши задачу проверить влажность и осмотреть
/// поле» не разрезаются.
fn split_multi_intent(question: &str) -> Option<(String, String)> {
    let lower = question.to_lowercase().replace('ё', "е");
    if let Some(pos) = question.find(';') {
        let left = question[..pos].trim();
        let right = question[pos + 1..].trim();
        if clause_has_cue(left) && clause_has_cue(right) {
            return Some((left.to_string(), right.to_string()));
        }
    }
    let mut from = 0usize;
    while let Some(rel) = lower[from..].find(" и ") {
        let pos = from + rel;
        let left = question[..pos].trim();
        let right = question[pos + 3..].trim();
        if clause_has_cue(left) && clause_has_cue(right) {
            return Some((left.to_string(), right.to_string()));
        }
        from = pos + 3;
    }
    None
}

/// Главная точка входа советника. Составные запросы («покажи задачи и посчитай
/// урожай») выполняются последовательно над одним состоянием, ответы
/// объединяются; одиночный запрос обрабатывается `ask_impl`.
pub fn ask(state: &State, question: &str, now_ms: u64) -> AdvisorReply {
    if let Some((left, right)) = split_multi_intent(question) {
        let initial_chat = state.chat.clone();
        let r1 = ask_impl(state, &left, now_ms);
        let mut out = ask_impl(&r1.state, &right, now_ms);
        out.answer = format!("{}\n\n{}", r1.answer, out.answer);
        out.intent = "multi".into();
        out.tool = "multi".into();
        out.task_added = r1.task_added || out.task_added;
        out.clarification = r1.clarification || out.clarification;
        out.entities = extract_entities(state, question, now_ms);
        out.state.chat = initial_chat;
        out.state.chat.push(ChatMsg {
            q: question.trim().to_string(),
            a: out.answer.clone(),
            ..ChatMsg::default()
        });
        let len = out.state.chat.len();
        if len > TASK_MAX_HISTORY {
            out.state.chat.drain(0..len - TASK_MAX_HISTORY);
        }
        return out;
    }
    ask_impl(state, question, now_ms)
}

fn ask_impl(state: &State, question: &str, now_ms: u64) -> AdvisorReply {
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
            checklist_action: None,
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
        let tokens: Vec<&str> = lower
            .split(|c: char| !c.is_alphabetic())
            .filter(|w| !w.is_empty())
            .collect();
        let mentions_task_words = tokens.iter().any(|w| {
            w.starts_with("задач")
                || matches!(*w, "дела" | "дело" | "дел" | "планах" | "плане" | "планы")
                || w.starts_with("напомин")
        });
        let is_delete =
            word_starts(&["удали", "убери", "сотри", "отмени"]) && lower.contains("задач");
        let is_complete = word_starts(&[
            "выполни",
            "заверши",
            "закрой",
            "отметь",
            "сделано",
        ]);
        let is_reopen = word_starts(&["верни", "переоткрой"])
            || (word_starts(&["открой"]) && parse_task_id(&lower).is_some());
        let is_done = (is_complete || is_reopen) && lower.contains("задач");
        let list_verbs = word_starts(&["покажи", "список", "перечисли", "выведи", "какие", "что"]);
        let list_context = mentions_task_words
            || contains_any(&lower, &["осталось", "невыполн", "открыт", "активн", "текущ"]);
        // Класс list от ML-модели принимаем только при явных словах задачи/плана:
        // иначе «что с северным полем» ошибочно открывало список задач.
        let is_list = (intent == "list" && looks_like_task_list(&lower))
            || (list_verbs && mentions_task_words)
            || (intent == "list" && list_context && mentions_task_words);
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

    // 1c. Погода вне агроконтекста и слишком короткие запросы — уточняем,
    // а не подставляем шаблон.
    if answer.is_none() && weather_out_of_domain(&lower) {
        intent = "unknown".into();
        tool = "advisor.clarify".into();
        clarification = true;
        answer = Some("Я локальный агропомощник Fiduce Agro: прогноз погоды по городам и другим планетам не входит в мои данные. Спросите о погодном сценарии для ваших полей, например: «Как погода влияет на урожай?».".into());
    }
    if answer.is_none()
        && (is_underspecified(&lower)
            || (contains_any(&lower, &["сделать", "сделай", "сделать?"])
                && contains_any(&lower, &["с полем", "с полями", "что то", "что-нибудь", "нибудь"])
                && !contains_any(
                    &lower,
                    &[
                        "урожа", "урожай", "сбор", "почв", "погод", "засух", "дожд", "прибыл",
                        "выручк", "затрат", "издержк", "рентабель", "деньг", "риск", "сравн",
                        "задач", "напомин", "список", "коэффициент", "источник", "объясни",
                    ],
                )))
    {
        intent = "unknown".into();
        tool = "advisor.clarify".into();
        clarification = true;
        answer = Some("Уточните, пожалуйста: речь об урожае, экономике, погоде, почве, данных, задачах или списке дел? Например: «Сколько прибыли у первого поля?» или «Запиши задачу: осмотреть поле 1 завтра».".into());
    }

    // 1d. Локальная мини-база знаний: детерминированный поиск по ключевым фразам.
    // Используется только для явных справочных вопросов и всегда показывает
    // источник, дату, достоверность и ограничения.
    if answer.is_none() {
        if let Some(entry) = crate::core::knowledge::find(&lower) {
            if find_field(state, &lower).is_none() {
                intent = "knowledge".into();
                tool = format!("knowledge.{}", entry.id);
                answer = Some(crate::core::knowledge::answer(entry));
            }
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
    if answer.is_none() {
        if let Some(a) = weather_change_answer(state, &contextual) {
            intent = "weather_change".into();
            tool = "yield.simulate_weather".into();
            answer = Some(a);
        }
    }
    let field_idx = find_field(state, &lower);
    let asks_explain = contains_any(
        &lower,
        &["почему", "объясни", "откуда", "разбери", "по шагам", "из чего", "покажи расчет"],
    );
    // Вопрос о методике/источниках/коэффициентах без привязки к полю — это
    // класс data, а не разбор конкретного участка.
    let meta_question = field_idx.is_none()
        && contains_any(
            &lower,
            &[
                "модел", "методик", "допущен", "источник", "коэффициент", "цифр",
                "можно ли верить", "стоит ли верить", "верить ли", "верить этим",
                "верить коэф", "доверять", "данн", "откуда",
            ],
        );
    if answer.is_none()
        && asks_explain
        && !meta_question
        && (field_idx.is_some()
            || contains_any(&lower, &["урожа", "урожай", "сбор", "прогноз", "урожайност"]))
    {
        if let Some(i) = field_idx {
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
    } else if answer.is_none()
        && field_idx.is_some()
        && contains_any(&lower, &["что с ", "что по "])
    {
        let i = field_idx.unwrap();
        intent = "explain".into();
        tool = "yield.breakdown".into();
        answer = Some(explain_field(state, i, &lower));
    }
    // 2b. Вопросы по конкретному полю: урожайность/сбор и экономика поля.
    if answer.is_none() && field_idx.is_some() && !meta_question {
        let i = field_idx.unwrap();
        let asks_money_field = contains_any(
            &lower,
            &[
                "прибыл", "выручк", "затрат", "издержк", "рентабель", "окуп", "доход",
                "расход", "деньг", "заработ", "себестоимост", "маржа", "экономик", "цен",
            ],
        );
        let asks_yield_field = contains_any(
            &lower,
            &[
                "урожа", "урожай", "урожайност", "сбор", "валов", "намолот", "тонн", "зерн",
                "прогноз",
            ],
        );
        if asks_money_field {
            intent = "money".into();
            tool = "economics.field".into();
            answer = Some(field_money_answer(state, i));
        } else if asks_yield_field {
            intent = "yield".into();
            tool = "yield.field".into();
            answer = Some(field_yield_answer(state, i));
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
                "какие у меня поля",
                "список пол",
                "покажи поля",
                "данные по пол",
                "перечисли мои поля",
                "перечисли поля",
                "мои поля",
                "сколько пол",
                "скок пол",
                "полей у меня",
                "полей в хозяйстве",
                "поля в хозяйстве",
            ],
        )
    {
        intent = "fields".into();
        tool = "fields.summary".into();
        answer = Some(fields_list_answer(state));
    }

    // 3. Если инструменты не сработали — классификация ML-моделью, при
    // неуверенности аккуратный доменный фолбэк по явным предметным словам.
    if answer.is_none() {
        let cls = &contextual_classification;
        intent = cls.intent.clone();
        if cls.thresholded || intent == "unknown" {
            if let Some(fb) = domain_intent_fallback(&lower) {
                intent = fb.to_string();
                tool = format!("advisor.{}", intent.as_str());
                answer = Some(advice_text(&working, &intent));
            } else {
                let pct = (cls.confidence * 100.0).round() as i64;
                intent = "unknown".into();
                tool = "advisor.clarify".into();
                clarification = true;
                answer = Some(format!(
                    "Я локальный помощник Fiduce Agro и не уверен, что понял запрос (уверенность {}%). Уточните, пожалуйста: речь об урожае, экономике, погоде, почве, данных, задачах или списке дел? Например: «Сколько прибыли у первого поля?» или «Запиши задачу: осмотреть поле 1 завтра».",
                    pct
                ));
            }
        } else if intent == "list" && !looks_like_task_list(&lower) {
            intent = "unknown".into();
            tool = "advisor.clarify".into();
            clarification = true;
            answer = Some("Уточните, пожалуйста: речь об урожае, экономике, погоде, почве, данных, задачах или списке дел? Например: «Сколько прибыли у первого поля?» или «Запиши задачу: осмотреть поле 1 завтра».".into());
        } else {
            // Явные предметные слова важнее случайной ошибки компактной модели
            // (например, «показатели почвы» → soil, «верить коэффициентам» → data).
            if let Some(fb) = domain_intent_fallback(&contextual) {
                intent = fb.to_string();
            }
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
        ..ChatMsg::default()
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
        source: None,
    }
}

/// Строка-подсказка о размере модели для интерфейса.
pub fn model_note() -> String {
    format!(
        "Локальный классификатор намерений на {} размеченных фразах; ответы собираются из расчётов модели и понятных шаблонов. Это не генеративная LLM и не замена агроному.",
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
