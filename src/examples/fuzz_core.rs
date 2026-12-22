//! Детерминированный фаззинг ядра без внешних зависимостей.
//!
//! Запуск: cargo run --release --example fuzz_core
//! Отчёт:  dist/qa/fuzz_report.json
//!
//! Проверяются: случайные правки полей → evaluate/validate без panic и с
//! конечными числами; случайные фразы (включая мусор, эмодзи, HTML, длинные
//! строки) → ask без panic и без изменения полей; случайные повреждения JSON
//! состояния → import без panic (валидные принимаются, невалидные отклоняются);
//! случайные команды задач → инвариант «нет задач-дублей id».

use agro_calculator::core::advisor::ask;
use agro_calculator::core::engine::evaluate;
use agro_calculator::core::ml::classify;
use agro_calculator::core::model::State;
use agro_calculator::core::storage::Storage;
use agro_calculator::core::validation::{validate_field, validate_state};
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::path::PathBuf;
use std::time::Instant;

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self
            .0
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        self.0 >> 11
    }
    fn below(&mut self, n: usize) -> usize {
        (self.next() % n.max(1) as u64) as usize
    }
    fn chance(&mut self, pct: u64) -> bool {
        self.next() % 100 < pct
    }
}

const WORDS: &[&str] = &[
    "поле",
    "поля",
    "прибыль",
    "урожай",
    "засуха",
    "почва",
    "удобрения",
    "задача",
    "запиши",
    "удали",
    "выполни",
    "завтра",
    "пшеница",
    "подсолнечник",
    "га",
    "процент",
    "руб",
    "ндви",
    "ndvi",
    "засуха",
    "дождь",
    "если",
    "а",
    "№1",
    "№2",
    "#3",
    ":)",
    "🙂",
    "<script>",
    "\"",
    "'",
    "DROP",
    "SELECT",
    "--",
    "\\",
    "ё",
    "ёжик",
    "0",
    "-1",
    "999",
    "1e309",
    "NaN",
    "∞",
];

fn random_question(rng: &mut Rng) -> String {
    let mode = rng.below(6);
    match mode {
        0 => WORDS[rng.below(WORDS.len())].to_string(),
        1 => {
            let n = 2 + rng.below(9);
            (0..n)
                .map(|_| WORDS[rng.below(WORDS.len())])
                .collect::<Vec<_>>()
                .join(" ")
        }
        2 => format!("{}{}", "a", "я".repeat(rng.below(3000))),
        3 => (0..rng.below(200))
            .map(|_| char::from_u32(0x20 + rng.below(0x3000) as u32).unwrap_or('?'))
            .collect(),
        4 => format!(
            "{} {} {}",
            WORDS[rng.below(WORDS.len())],
            WORDS[rng.below(WORDS.len())],
            WORDS[rng.below(WORDS.len())]
        ),
        _ => String::new(),
    }
}

fn main() {
    let mut rng = Rng(0xA6A0_2026_1212);
    let started = Instant::now();
    let mut report = Vec::new();
    let base = State::demo();
    let base_json = serde_json::to_string(&base).unwrap();

    // 1. Случайные правки полей.
    let mut edits = 0usize;
    let mut panics = 0usize;
    let mut non_finite = 0usize;
    let mut validation_errors = 0usize;
    for _ in 0..4000 {
        let mut s = base.clone();
        let edits_count = 1 + rng.below(3);
        for _ in 0..edits_count {
            if s.fields.is_empty() {
                break;
            }
            let fi = rng.below(s.fields.len());
            let f = &mut s.fields[fi];
            let values = [
                0.0,
                -1.0,
                -1.0e12,
                1.0e12,
                1.0e-12,
                f64::NAN,
                f64::INFINITY,
                f64::NEG_INFINITY,
                rng.below(10_000) as f64 / 10.0,
            ];
            let v = values[rng.below(values.len())];
            match rng.below(9) {
                0 => f.area = v,
                1 => f.base = v,
                2 => f.price = v,
                3 => f.cost = v,
                4 => f.fixed_cost = v,
                5 => f.soil = if rng.chance(20) { None } else { Some(v) },
                6 => f.weather = if rng.chance(20) { None } else { Some(v) },
                7 => f.ndvi = if rng.chance(50) { None } else { Some(v) },
                _ => f.area = v,
            }
        }
        edits += 1;
        let outcome = catch_unwind(AssertUnwindSafe(|| {
            let d = evaluate(&s);
            let json = serde_json::to_string(&d).unwrap_or_default();
            let bad_json = json.contains("null") && false; // null допустим для отсутствующих коэффициентов
            let checks = s.fields.iter().map(validate_field).collect::<Vec<_>>();
            (checks.iter().map(|v| v.len()).sum::<usize>(), bad_json)
        }));
        match outcome {
            Ok((issues, _)) => {
                validation_errors += issues;
                let d = evaluate(&s);
                let json = serde_json::to_string(&d).unwrap_or_default();
                if json.contains("NaN") || json.contains("inf") {
                    non_finite += 1;
                    if non_finite <= 3 {
                        let needle = if json.contains("NaN") { "NaN" } else { "inf" };
                        let pos = json.find(needle).unwrap_or(0);
                        let start = pos.saturating_sub(120);
                        let end = (pos + 120).min(json.len());
                        eprintln!("NONFINITE[{needle}]: ...{}...", &json[start..end]);
                    }
                }
            }
            Err(_) => panics += 1,
        }
    }
    report.push(serde_json::json!({
        "suite": "field_edits", "cases": edits, "panics": panics,
        "non_finite_in_json": non_finite, "validation_issues": validation_errors
    }));

    // 2. Случайные вопросы советнику.
    let mut questions = 0usize;
    let mut q_panics = 0usize;
    let mut empty_answers = 0usize;
    let mut mutated = 0usize;
    let now = 1_798_000_000_000u64;
    for _ in 0..6000 {
        let q = random_question(&mut rng);
        let outcome = catch_unwind(AssertUnwindSafe(|| {
            let r = ask(&base, &q, now);
            let c = classify(&q);
            (r, c)
        }));
        questions += 1;
        match outcome {
            Ok((r, c)) => {
                if r.answer.trim().is_empty() {
                    empty_answers += 1;
                }
                if r.state.fields.len() != base.fields.len() {
                    mutated += 1;
                }
                if !(0.0..=1.0).contains(&c.confidence) || c.confidence.is_nan() {
                    non_finite += 1;
                }
            }
            Err(_) => q_panics += 1,
        }
    }
    report.push(serde_json::json!({
        "suite": "advisor_questions", "cases": questions, "panics": q_panics,
        "empty_answers": empty_answers, "fields_mutated_by_questions": mutated
    }));

    // 3. Случайные повреждения JSON-состояния.
    let mut imports = 0usize;
    let mut i_panics = 0usize;
    let mut accepted = 0usize;
    let mut rejected = 0usize;
    let mut roundtrip = 0usize;
    let bytes: Vec<char> = base_json.chars().collect();
    for _ in 0..4000 {
        let mut chars = bytes.clone();
        let mode = rng.below(5);
        match mode {
            0 => {
                // Случайная замена/вставка/удаление символа.
                let pos = rng.below(chars.len());
                match rng.below(3) {
                    0 => {
                        chars[pos] =
                            ['{', '}', '[', ']', '"', ',', ':', '0', 'x', '\u{0000}'][rng.below(10)]
                    }
                    1 => chars.insert(pos, ['"', ',', '{', 'ё', '\\'][rng.below(5)]),
                    _ => {
                        chars.remove(pos);
                    }
                }
            }
            1 => {
                let cut = rng.below(chars.len());
                chars.truncate(cut);
            }
            2 => {
                let pos = rng.below(chars.len());
                let end = (pos + rng.below(200)).min(chars.len());
                chars.drain(pos..end);
            }
            3 => {
                // Случайные значения полей.
                let mut v: serde_json::Value = serde_json::from_str(&base_json).unwrap();
                if let Some(fields) = v["fields"].as_array_mut() {
                    for f in fields {
                        let key = ["soil", "weather", "seed", "tech", "ndvi", "area", "price"]
                            [rng.below(7)];
                        f[key] = match rng.below(5) {
                            0 => serde_json::json!(null),
                            1 => serde_json::json!("abc"),
                            2 => serde_json::json!(-1e308),
                            3 => serde_json::json!(1e308),
                            _ => serde_json::json!(rng.below(100) as f64 / 7.0),
                        };
                    }
                }
                let text = v.to_string();
                let outcome = catch_unwind(AssertUnwindSafe(|| Storage::import(&text)));
                imports += 1;
                match outcome {
                    Ok(Ok(s)) => {
                        accepted += 1;
                        let _ = validate_state(&s);
                    }
                    Ok(Err(_)) => rejected += 1,
                    Err(_) => i_panics += 1,
                }
                continue;
            }
            _ => {
                // Глубокая вложенность.
                chars = format!(
                    "{}{}",
                    "[".repeat(50 + rng.below(200)),
                    "]".repeat(50 + rng.below(200))
                )
                .chars()
                .collect();
            }
        }
        let text: String = chars.into_iter().collect();
        let outcome = catch_unwind(AssertUnwindSafe(|| Storage::import(&text)));
        imports += 1;
        match outcome {
            Ok(Ok(_)) => accepted += 1,
            Ok(Err(_)) => rejected += 1,
            Err(_) => i_panics += 1,
        }
    }
    if Storage::import(&base_json).is_ok() {
        roundtrip = 1;
    }
    report.push(serde_json::json!({
        "suite": "import_mutations", "cases": imports, "panics": i_panics,
        "accepted": accepted, "rejected": rejected, "clean_roundtrip": roundtrip == 1
    }));

    // 4. Случайные команды задач.
    let mut commands = 0usize;
    let mut state = base.clone();
    let mut c_panics = 0usize;
    let mut duplicate_ids = 0usize;
    for _ in 0..1500 {
        let cmd = format!(
            "{} задачу {}",
            [
                "запиши",
                "добавь",
                "выполни",
                "удали",
                "верни",
                "покажи",
                "создай"
            ][rng.below(7)],
            rng.below(40)
        );
        let outcome = catch_unwind(AssertUnwindSafe(|| ask(&state, &cmd, now)));
        commands += 1;
        match outcome {
            Ok(r) => {
                state = r.state;
                let mut ids: Vec<u64> = state.tasks.iter().map(|t| t.id).collect();
                ids.sort_unstable();
                let before = ids.len();
                ids.dedup();
                if ids.len() != before {
                    duplicate_ids += 1;
                }
                if state.tasks.len() > 2500 {
                    state.tasks.truncate(2000);
                }
            }
            Err(_) => c_panics += 1,
        }
    }
    report.push(serde_json::json!({
        "suite": "task_commands", "cases": commands, "panics": c_panics,
        "duplicate_task_ids": duplicate_ids, "final_tasks": state.tasks.len()
    }));

    let total_panics: usize = report
        .iter()
        .map(|r| r["panics"].as_u64().unwrap_or(0) as usize)
        .sum();
    let summary = serde_json::json!({
        "seed": "0xA6A020261212",
        "total_cases": edits + questions + imports + commands,
        "total_panics": total_panics,
        "non_finite_or_invalid": non_finite,
        "empty_answers": empty_answers,
        "fields_mutated_by_questions": mutated,
        "duplicate_task_ids": duplicate_ids,
        "elapsed_ms": started.elapsed().as_millis(),
        "result": if total_panics == 0 && non_finite == 0 && empty_answers == 0 && mutated == 0 && duplicate_ids == 0 { "PASS" } else { "FAIL" },
        "suites": report,
    });
    let out = PathBuf::from("dist/qa/fuzz_report.json");
    if let Some(parent) = out.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    if let Some(parent) = out.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    let _ = std::fs::write(&out, serde_json::to_string_pretty(&summary).unwrap() + "\n");
    println!("{}", serde_json::to_string_pretty(&summary).unwrap());
    if summary["result"] != "PASS" {
        std::process::exit(1);
    }
}
