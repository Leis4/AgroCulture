//! Расширенный бенчмарк Rust-ядра (release).
//!
//! Запуск: cargo run --release --example bench_core
//! Отчёт:  docs/reports/perf_core.json
//!
//! Две методики:
//! - measure(): каждое измерение — один вызов (Instant вокруг вызова), µs;
//! - measure_batch_ns(): серия из ops вызовов с разными входами, ns/операцию
//!   (позволяет честно измерять десятки наносекунд, не упираясь в таймер).
//! Во всех случаях входы и результаты пропущены через `std::hint::black_box`,
//! поэтому компилятор не может свернуть вычисления.
//!
//! Criterion не подключён: он тянет отдельное дерево dev-зависимостей, а
//! собственная методика с black_box и p50/p95/p99 уже воспроизводима и
//! не увеличивает поверхность зависимостей релиза.

use agro_calculator::core::advisor::{advice_text, ask};
use agro_calculator::core::analytics::{
    crop_summary, field_breakdown, forecast_chart, risks, sensitivity,
};
use agro_calculator::core::checks::three_checks;
use agro_calculator::core::economics::farm_economics;
use agro_calculator::core::engine::evaluate;
use agro_calculator::core::ml::classify;
use agro_calculator::core::model::{Field, State};
use agro_calculator::core::reports::report_text;
use agro_calculator::core::storage::Storage;
use agro_calculator::core::validation::validate_state;
use agro_calculator::core::yield_model::{calc_field, field_volume, yield_per_hectare};
use std::hint::black_box;
use std::path::PathBuf;
use std::time::Instant;

struct Stats {
    mean_us: f64,
    median_us: f64,
    p95_us: f64,
    p99_us: f64,
    ops_per_sec: f64,
}

fn round4(v: f64) -> f64 {
    (v * 10_000.0).round() / 10_000.0
}

fn finish(mut samples: Vec<f64>, total_secs: f64, ops: usize) -> Stats {
    samples.sort_by(|a, b| a.total_cmp(b));
    let mean = samples.iter().sum::<f64>() / samples.len() as f64;
    let median = samples[samples.len() / 2];
    let p95 = samples[((samples.len() as f64 * 0.95) as usize).min(samples.len() - 1)];
    let p99 = samples[((samples.len() as f64 * 0.99) as usize).min(samples.len() - 1)];
    Stats {
        mean_us: round4(mean),
        median_us: round4(median),
        p95_us: round4(p95),
        p99_us: round4(p99),
        ops_per_sec: (ops as f64 / total_secs).round(),
    }
}

fn measure<F: FnMut()>(iters: usize, mut f: F) -> Stats {
    // Прогрев: страницы кэша, OnceLock модели, аллокаторы.
    for _ in 0..(iters / 10).max(10) {
        f();
    }
    let mut samples = Vec::with_capacity(iters);
    let total = Instant::now();
    for _ in 0..iters {
        let t = Instant::now();
        f();
        samples.push(t.elapsed().as_nanos() as f64 / 1000.0);
    }
    let total_secs = total.elapsed().as_secs_f64();
    finish(samples, total_secs, iters)
}

/// Серия из `ops` вызовов с индексом `0..ops`, результат в наносекундах на операцию.
fn measure_batch_ns<F: FnMut(usize)>(rounds: usize, ops: usize, mut f: F) -> Stats {
    for i in 0..(ops.min(256)) {
        black_box(f(i));
    }
    let mut samples = Vec::with_capacity(rounds);
    let total = Instant::now();
    for _ in 0..rounds {
        let t = Instant::now();
        for i in 0..ops {
            black_box(f(i));
        }
        samples.push(t.elapsed().as_nanos() as f64 / ops as f64);
    }
    let total_secs = total.elapsed().as_secs_f64();
    finish(samples, total_secs, rounds * ops)
}

fn make_state(base: &State, count: usize) -> State {
    let mut big = State::demo();
    big.fields.clear();
    for i in 0..count {
        let mut f: Field = base.fields[i % 2].clone();
        f.id = (i + 1) as u64;
        f.name = format!("Поле {}", i + 1);
        f.area = 50.0 + (i % 97) as f64;
        big.fields.push(f);
    }
    big
}

fn main() {
    let demo = State::demo();
    let mut eight = State::demo();
    for i in 3..=8u64 {
        let mut f: Field = demo.fields[(i as usize) % 2].clone();
        f.id = i;
        f.name = format!("Поле {i}");
        eight.fields.push(f);
    }
    let big100 = make_state(&demo, 100);
    let big1000 = make_state(&demo, 1_000);
    let big10000 = make_state(&demo, 10_000);
    let mut micro_fields = Vec::with_capacity(64);
    for i in 0..64u64 {
        let mut f = demo.fields[(i as usize) % 2].clone();
        f.id = i + 1;
        f.area = 40.0 + (i as f64) * 1.37;
        f.base = 2.4 + (i as f64) * 0.031;
        micro_fields.push(f);
    }

    let mut out = Vec::new();
    let mut add = |name: &str, unit: &str, iters: usize, s: Stats| {
        out.push(serde_json::json!({
            "benchmark": name,
            "unit": unit,
            "iterations": iters,
            "mean_ns": if unit == "ns" { Some(s.mean_us) } else { None },
            "median_ns": if unit == "ns" { Some(s.median_us) } else { None },
            "p95_ns": if unit == "ns" { Some(s.p95_us) } else { None },
            "p99_ns": if unit == "ns" { Some(s.p99_us) } else { None },
            "mean_us": if unit == "ns" { None } else { Some(s.mean_us) },
            "median_us": if unit == "ns" { None } else { Some(s.median_us) },
            "p95_us": if unit == "ns" { None } else { Some(s.p95_us) },
            "p99_us": if unit == "ns" { None } else { Some(s.p99_us) },
            "ops_per_sec": s.ops_per_sec
        }));
    };

    // Наносекундные микробенчмарки: честные batch-замеры с black_box.
    let n = 200;
    let ops = 2_000;
    add(
        "micro_yield_apply_coefficients",
        "ns",
        n * ops,
        measure_batch_ns(n, ops, |i| {
            let _ = black_box(yield_per_hectare(black_box(&micro_fields[i % 64]), 1.0));
        }),
    );
    add(
        "micro_field_volume",
        "ns",
        n * ops,
        measure_batch_ns(n, ops, |i| {
            let _ = black_box(field_volume(black_box(&micro_fields[i % 64]), 1.0));
        }),
    );
    add(
        "micro_calc_field_full",
        "ns",
        n * ops,
        measure_batch_ns(n, ops, |i| {
            let _ = black_box(calc_field(black_box(&micro_fields[i % 64]), 1.0));
        }),
    );
    add(
        "micro_yield_times_area",
        "ns",
        n * ops,
        measure_batch_ns(n, ops, |i| {
            let f = black_box(&micro_fields[i % 64]);
            let y = yield_per_hectare(f, 1.0);
            let _ = black_box(y * f.area);
        }),
    );

    let n = 20_000;
    add(
        "evaluate_2_fields",
        "us",
        n,
        measure(n, || {
            black_box(evaluate(black_box(&demo)));
        }),
    );
    let n = 5_000;
    add(
        "evaluate_8_fields",
        "us",
        n,
        measure(n, || {
            black_box(evaluate(black_box(&eight)));
        }),
    );
    for (name, state, iters) in [
        ("evaluate_100_fields", &big100, 2_000usize),
        ("evaluate_1000_fields", &big1000, 300),
        ("evaluate_10000_fields", &big10000, 40),
    ] {
        add(
            name,
            "us",
            iters,
            measure(iters, || {
                black_box(evaluate(black_box(state)));
            }),
        );
    }

    // Компоненты полного evaluate (2 поля): видно, что именно стоит времени.
    for (name, iters, run) in [
        ("component_report_text_2_fields", 10_000usize, 0u8),
        ("component_advice_all_7_2_fields", 10_000, 1),
        ("component_sensitivity_2_fields", 10_000, 2),
        ("component_three_checks_2_fields", 10_000, 3),
        ("component_farm_economics_2_fields", 10_000, 4),
    ] {
        add(
            name,
            "us",
            iters,
            measure(iters, || match run {
                0 => {
                    black_box(report_text(black_box(&demo)));
                }
                1 => {
                    let mut acc = 0usize;
                    for intent in ["yield", "weather", "soil", "money", "data", "list", "unknown"] {
                        acc += black_box(advice_text(black_box(&demo), intent)).len();
                    }
                    black_box(acc);
                }
                2 => {
                    black_box(sensitivity(black_box(&demo.fields)));
                }
                3 => {
                    black_box(three_checks(black_box(&demo)));
                }
                _ => {
                    black_box(farm_economics(black_box(&demo.fields), 1.0));
                }
            }),
        );
    }

    // Компоненты evaluate на 1000 полей: где исчезает время при масштабе.
    for (name, iters, run) in [
        ("component_report_text_1000_fields", 200usize, 0u8),
        ("component_sensitivity_1000_fields", 200, 1),
        ("component_three_checks_1000_fields", 200, 2),
        ("component_crop_summary_1000_fields", 200, 3),
        ("component_risks_1000_fields", 200, 4),
        ("component_forecast_chart_1000_fields", 200, 5),
        ("component_validate_1000_fields", 500, 6),
        ("component_breakdown_1000_fields", 200, 7),
    ] {
        add(
            name,
            "us",
            iters,
            measure(iters, || match run {
                0 => {
                    black_box(report_text(black_box(&big1000)));
                }
                1 => {
                    black_box(sensitivity(black_box(&big1000.fields)));
                }
                2 => {
                    black_box(three_checks(black_box(&big1000)));
                }
                3 => {
                    black_box(crop_summary(black_box(&big1000.fields), 1.0));
                }
                4 => {
                    black_box(risks(black_box(&big1000)));
                }
                5 => {
                    black_box(forecast_chart(black_box(&big1000.fields)));
                }
                6 => {
                    black_box(validate_state(black_box(&big1000)));
                }
                _ => {
                    black_box(
                        big1000
                            .fields
                            .iter()
                            .map(|f| field_breakdown(f, 1.0))
                            .collect::<Vec<_>>(),
                    );
                }
            }),
        );
    }

    let n = 50_000;
    let questions = [
        "сколько прибыли у первого поля",
        "какой прогноз урожая",
        "что будет при засухе",
        "покажи задачи",
        "какие удобрения нужны",
    ];
    let mut qi = 0usize;
    add(
        "ml_classify",
        "us",
        n,
        measure(n, || {
            qi += 1;
            black_box(classify(black_box(questions[qi % questions.len()])));
        }),
    );
    let n = 5_000;
    let mut ai = 0usize;
    add(
        "advisor_ask",
        "us",
        n,
        measure(n, || {
            ai += 1;
            black_box(ask(
                black_box(&demo),
                questions[ai % questions.len()],
                1_798_000_000_000,
            ));
        }),
    );
    let n = 20_000;
    add(
        "validate_state",
        "us",
        n,
        measure(n, || {
            black_box(validate_state(black_box(&demo)));
        }),
    );
    let n = 20_000;
    let json = serde_json::to_string(&demo).unwrap();
    add(
        "state_json_serialize",
        "us",
        n,
        measure(n, || {
            black_box(serde_json::to_string(black_box(&demo)).unwrap());
        }),
    );
    let n = 20_000;
    add(
        "state_json_parse",
        "us",
        n,
        measure(n, || {
            let _: State = serde_json::from_str(black_box(&json)).unwrap();
        }),
    );

    // Диск: отдельный временный файл (SSD, NTFS).
    let path: PathBuf =
        std::env::temp_dir().join(format!("fiduce-bench-{}.json", std::process::id()));
    let storage = Storage::new(&path);
    let n = 300;
    add(
        "storage_save_atomic",
        "us",
        n,
        measure(n, || {
            storage.save(black_box(&demo)).unwrap();
        }),
    );
    let n = 1_000;
    add(
        "storage_load",
        "us",
        n,
        measure(n, || {
            black_box(storage.load().unwrap());
        }),
    );
    let n = 200;
    add(
        "commit_cycle_validate_eval_save",
        "us",
        n,
        measure(n, || {
            let _ = validate_state(black_box(&demo));
            let _ = evaluate(black_box(&demo));
            storage.save(black_box(&demo)).unwrap();
        }),
    );
    let _ = std::fs::remove_file(&path);
    let _ = std::fs::remove_file(path.with_extension("json.bak"));

    let report = serde_json::json!({
        "profile": "release",
        "cpu": std::env::var("PROCESSOR_IDENTIFIER").unwrap_or_default(),
        "arch": std::env::consts::ARCH,
        "os": std::env::consts::OS,
        "method": "single thread; Instant per call (us) or batch timing per op (ns); inputs and outputs through std::hint::black_box; p50 = sorted[len/2], p95/p99 by index; warmup 10% (or min 10)",
        "criterion_note": "Criterion not added: custom harness already uses black_box and p50/p95/p99 without extra dev-dependency tree",
        "note": "SSD: системный TEMP; размеры входных состояний: 2/8/100/1000/10000 полей демо-структуры",
        "benchmarks": out
    });
    let out_path = std::env::var("FIDUCE_BENCH_OUT")
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from("docs/reports/perf_core.json"));
    if let Some(parent) = out_path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    std::fs::write(
        &out_path,
        serde_json::to_string_pretty(&report).unwrap() + "\n",
    )
    .unwrap();
    for row in report["benchmarks"].as_array().unwrap() {
        let name = row["benchmark"].as_str().unwrap();
        if row["unit"] == "ns" {
            println!(
                "{:38} median={:>9.2} ns  p95={:>9.2} ns  p99={:>9.2} ns  {:>11} оп/с",
                name,
                row["median_ns"].as_f64().unwrap(),
                row["p95_ns"].as_f64().unwrap(),
                row["p99_ns"].as_f64().unwrap(),
                row["ops_per_sec"].as_f64().unwrap() as u64
            );
        } else {
            println!(
                "{:38} median={:>10.2} µs  p95={:>10.2} µs  p99={:>10.2} µs  {:>9} оп/с",
                name,
                row["median_us"].as_f64().unwrap(),
                row["p95_us"].as_f64().unwrap(),
                row["p99_us"].as_f64().unwrap(),
                row["ops_per_sec"].as_f64().unwrap() as u64
            );
        }
    }
}
