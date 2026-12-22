//! CLI-утилита ядра Fiduce Agro.
//!
//! Без аргументов выводит контрольную строку (совместимость с README).
//! Команды:
//!   agro-cli check            — три обязательные проверки на учебном примере
//!   agro-cli evaluate         — JSON производного результата для примера
//!   agro-cli ask "вопрос"     — ответ локального советника
//!   agro-cli intelligence-report [FILE] — воспроизводимый intelligence_report.json
//!   agro-cli eval-json FILE   — пакетная оценка советника по JSON-набору запросов
//!   agro-cli bench            — микро-замеры ядра (без внешних зависимостей)

use agro_calculator::core::advisor::ask;
use agro_calculator::core::checks::three_checks;
use agro_calculator::core::engine::evaluate;
use agro_calculator::core::ml::{classify, model_samples};
use agro_calculator::core::model::State;
use serde::Deserialize;
use serde_json::json;
use std::time::Instant;

#[derive(Deserialize)]
struct EvalCase {
    query: String,
    #[serde(default)]
    now_ms: Option<u64>,
}

/// 2026-12-21 10:00:00 UTC — фиксированная точка отсчёта для воспроизводимых
/// проверок сроков задач в независимом наборе.
const EVAL_NOW_MS: u64 = 1_797_847_200_000;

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
        Some("llm-ask") => {
            use std::io::Write;
            let question = args.get(1).cloned().unwrap_or_default();
            if question.trim().is_empty() {
                eprintln!("Использование: agro-cli llm-ask \"вопрос\"");
                std::process::exit(2);
            }
            let state = State::demo();
            let mut streamed = false;
            let reply = agro_calculator::core::llm::ask_with_llm(&state, &question, 0, |piece| {
                streamed = true;
                print!("{piece}");
                let _ = std::io::stdout().flush();
            });
            if !streamed {
                println!("{}", reply.answer);
            } else {
                println!();
            }
            eprintln!("[source: {}]", reply.source.as_deref().unwrap_or("core"));
            if reply.source.as_deref() != Some("llm") && reply.source.as_deref() != Some("llm-cancelled") {
                // В fallback-режиме текст уже напечатан выше только если стриминг был.
                if streamed {
                    println!("{}", reply.answer);
                }
            }
        }
        Some("intelligence-report") => {
            let state = State::demo();
            let derived = evaluate(&state);
            let questions = [
                ("profitability", "Как улучшить прибыльность?"),
                ("yield", "Какой прогноз урожая?"),
                ("risk", "Какие риски на полях?"),
                ("weather", "Что будет при неблагоприятной погоде?"),
                ("data", "Какие данные нужны для точного прогноза?"),
            ];
            let answers: Vec<serde_json::Value> = questions
                .iter()
                .map(|(id, q)| {
                    let r = ask(&state, q, 0);
                    json!({
                        "id": id,
                        "question": q,
                        "intent": r.intent,
                        "tool": r.tool,
                        "answer": r.answer,
                    })
                })
                .collect();
            let checks: Vec<serde_json::Value> = three_checks(&state)
                .into_iter()
                .map(|c| json!({"name": c.name, "ok": c.ok, "input": c.input,
                                 "expected": c.expected, "actual": c.actual}))
                .collect();
            let scenarios: Vec<serde_json::Value> = derived
                .scenarios
                .iter()
                .map(|(k, e)| json!({"key": k, "revenue": e.r, "cost": e.c, "profit": e.p,
                                      "volume": e.t, "note": "сценарий чувствительности, не вероятность"}))
                .collect();
            let report = json!({
                "schema": "fiduce-intelligence-report/1.0",
                "version": "1.0",
                "source": "agro-cli intelligence-report",
                "deterministic": true,
                "example": "контрольный пример 760 т на 200 га",
                "checks": checks,
                "scenarios": scenarios,
                "answers": answers,
                "derived": derived,
                "limitations": [
                    "Коэффициенты требуют калибровки по локальным измерениям.",
                    "NDVI не входит в формулу урожайности.",
                    "Сценарии — чувствительность, а не вероятностный интервал.",
                    "Спутниковая сетка и БПЛА модельные; погодные API не подключены.",
                ],
            });
            let text = match serde_json::to_string_pretty(&report) {
                Ok(s) => s + "\n",
                Err(e) => {
                    eprintln!("ошибка сериализации: {e}");
                    std::process::exit(1);
                }
            };
            if let Some(path) = args.get(1) {
                if let Err(e) = std::fs::write(path, text) {
                    eprintln!("не удалось записать {path}: {e}");
                    std::process::exit(1);
                }
                println!("intelligence report: {path}");
            } else {
                print!("{text}");
            }
            if !checks.iter().all(|c| c["ok"] == true) {
                std::process::exit(1);
            }
        }
        Some("eval-json") => {
            let Some(path) = args.get(1) else {
                eprintln!("использование: agro-cli eval-json <файл.json>");
                std::process::exit(2);
            };
            let raw = match std::fs::read_to_string(path) {
                Ok(s) => s,
                Err(e) => {
                    eprintln!("не удалось прочитать {}: {e}", path);
                    std::process::exit(1);
                }
            };
            let cases: Vec<EvalCase> = match serde_json::from_str(&raw) {
                Ok(c) => c,
                Err(e) => {
                    eprintln!("некорректный JSON: {e}");
                    std::process::exit(1);
                }
            };
            let base = State::demo();
            let mut rows = Vec::with_capacity(cases.len());
            for case in &cases {
                let reply = ask(&base, &case.query, case.now_ms.unwrap_or(EVAL_NOW_MS));
                let classification = reply.classification.as_ref().map(|c| {
                    json!({
                        "intent": c.intent,
                        "top_intent": c.top_intent,
                        "confidence": c.confidence,
                        "thresholded": c.thresholded,
                    })
                });
                rows.push(json!({
                    "query": case.query,
                    "intent": reply.intent,
                    "tool": reply.tool,
                    "answer": reply.answer,
                    "task_added": reply.task_added,
                    "clarification": reply.clarification,
                    "classification": classification,
                    "entities": reply.entities,
                    "tasks": reply.state.tasks,
                }));
            }
            println!(
                "{}",
                serde_json::to_string_pretty(&rows).unwrap_or_else(|_| "[]".into())
            );
        }
        Some("bench") => bench(),
        Some("--help") | Some("-h") => {
            println!("agro-cli [check|evaluate|ask <вопрос>|eval-json <файл>|bench]");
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
