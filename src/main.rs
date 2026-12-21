//! CLI-утилита ядра Fiduce Agro.
//!
//! Без аргументов выводит контрольную строку (совместимость с README).
//! Команды:
//!   agro-cli check            — три обязательные проверки на учебном примере
//!   agro-cli evaluate         — JSON производного результата для примера
//!   agro-cli ask "вопрос"     — ответ локального советника
//!   agro-cli bench            — микро-замеры ядра (без внешних зависимостей)

use agro_calculator::core::advisor::ask;
use agro_calculator::core::checks::three_checks;
use agro_calculator::core::engine::evaluate;
use agro_calculator::core::ml::{classify, model_samples};
use agro_calculator::core::model::State;
use std::time::Instant;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        None => {
            println!("AgroCalculator: общая точка входа");
        }
        Some("check") => {
            let state = State::demo();
            let checks = three_checks(&state);
            for c in &checks {
                println!(
                    "[{}] {} | вход: {} | ожидание: {} | факт: {}",
                    if c.ok { "PASS" } else { "FAIL" },
                    c.name,
                    c.input,
                    c.expected,
                    c.actual
                );
            }
            if checks.iter().any(|c| !c.ok) {
                std::process::exit(1);
            }
        }
        Some("evaluate") => {
            let state = State::demo();
            let d = evaluate(&state);
            match serde_json::to_string_pretty(&d) {
                Ok(s) => println!("{s}"),
                Err(e) => {
                    eprintln!("ошибка сериализации: {e}");
                    std::process::exit(1);
                }
            }
        }
        Some("ask") => {
            let question = args.get(1).cloned().unwrap_or_default();
            if question.trim().is_empty() {
                eprintln!("использование: agro-cli ask \"вопрос\"");
                std::process::exit(2);
            }
            let state = State::demo();
            let reply = ask(&state, &question, 0);
            println!("intent: {} | tool: {}", reply.intent, reply.tool);
            println!("{}", reply.answer);
        }
        Some("bench") => bench(),
        Some("--help") | Some("-h") => {
            println!("agro-cli [check|evaluate|ask <вопрос>|bench]");
        }
        Some(other) => {
            eprintln!("неизвестная команда: {other}");
            std::process::exit(2);
        }
    }
}

fn bench() {
    let state = State::demo();
    let n = 100_000u32;

    let t0 = Instant::now();
    let mut acc = 0.0;
    for _ in 0..n {
        acc += evaluate(&state).scenarios["1"].t;
    }
    let full = t0.elapsed().as_secs_f64() * 1000.0 / n as f64;

    let t0 = Instant::now();
    let mut count = 0usize;
    for _ in 0..n {
        if classify("сколько будет урожая").intent == "yield" {
            count += 1;
        }
    }
    let ml_ms = t0.elapsed().as_secs_f64() * 1000.0 / n as f64;

    let t0 = Instant::now();
    for i in 0..10_000u32 {
        let _ = ask(
            &state,
            "Запиши задачу: проверить влажность поля 2 завтра",
            1_700_000_000_000 + i as u64,
        );
    }
    let ask_ms = t0.elapsed().as_secs_f64() * 1000.0 / 10_000.0;

    println!("evaluate(2 поля): {:.4} мс/вызов (acc={:.1})", full, acc);
    println!(
        "ML classify:      {:.4} мс/вызов (samples={}, hits={})",
        ml_ms,
        model_samples(),
        count
    );
    println!("advisor ask:      {:.4} мс/вызов", ask_ms);
}
