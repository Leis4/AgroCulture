//! Расширенный бенчмарк Rust-ядра (release).
//!
//! Запуск: cargo run --release --example bench_core
//! Отчёт:  docs/reports/perf_core.json
//!
//! Измеряется медиана и p95 времени одного вызова (наносекунды/микросекунды)
//! для evaluate (2 и 8 полей), классификации ML, советника, валидации,
//! сериализации состояния, сохранения/загрузки Storage и полного цикла
//! commit_state (валидация + evaluate + сохранение).

use agro_calculator::core::advisor::ask;
use agro_calculator::core::engine::evaluate;
use agro_calculator::core::ml::classify;
use agro_calculator::core::model::{Field, State};
use agro_calculator::core::storage::Storage;
use agro_calculator::core::validation::validate_state;
use std::path::PathBuf;
use std::time::Instant;

struct Stats {
    mean_us: f64,
    median_us: f64,
    p95_us: f64,
    p99_us: f64,
    ops_per_sec: f64,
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
        ops_per_sec: (iters as f64 / total_secs).round(),
    }
}

fn round4(v: f64) -> f64 {
    (v * 10_000.0).round() / 10_000.0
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

    let mut out = Vec::new();
    let mut add = |name: &str, iters: usize, s: Stats| {
        out.push(serde_json::json!({
            "benchmark": name,
            "iterations": iters,
            "mean_us": s.mean_us,
            "median_us": s.median_us,
            "p95_us": s.p95_us,
            "p99_us": s.p99_us,
            "ops_per_sec": s.ops_per_sec
        }));
    };

    let n = 20_000;
    add(
        "evaluate_2_fields",
        n,
        measure(n, || {
            std::hint::black_box(evaluate(std::hint::black_box(&demo)));
        }),
    );
    let n = 5_000;
    add(
        "evaluate_8_fields",
        n,
        measure(n, || {
            std::hint::black_box(evaluate(std::hint::black_box(&eight)));
        }),
    );

    // Нагрузочный масштаб: 100 / 1 000 / 10 000 полей (требование ТЗ).
    for (count, iters) in [(100usize, 2_000usize), (1_000, 500), (10_000, 100)] {
        let mut big = State::demo();
        big.fields.clear();
        for i in 0..count {
            let mut f: Field = demo.fields[i % 2].clone();
            f.id = (i + 1) as u64;
            f.name = format!("Поле {}", i + 1);
            f.area = 50.0 + (i % 97) as f64;
            big.fields.push(f);
        }
        add(
            &format!("evaluate_{count}_fields"),
            iters,
            measure(iters, || {
                std::hint::black_box(evaluate(std::hint::black_box(&big)));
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
        n,
        measure(n, || {
            qi += 1;
            std::hint::black_box(classify(std::hint::black_box(
                questions[qi % questions.len()],
            )));
        }),
    );
    let n = 5_000;
    let mut ai = 0usize;
    add(
        "advisor_ask",
        n,
        measure(n, || {
            ai += 1;
            std::hint::black_box(ask(
                std::hint::black_box(&demo),
                questions[ai % questions.len()],
                1_798_000_000_000,
            ));
        }),
    );
    let n = 20_000;
    add(
        "validate_state",
        n,
        measure(n, || {
            std::hint::black_box(validate_state(std::hint::black_box(&demo)));
        }),
    );
    let n = 20_000;
    let json = serde_json::to_string(&demo).unwrap();
    add(
        "state_json_serialize",
        n,
        measure(n, || {
            std::hint::black_box(serde_json::to_string(std::hint::black_box(&demo)).unwrap());
        }),
    );
    let n = 20_000;
    add(
        "state_json_parse",
        n,
        measure(n, || {
            let _: State = serde_json::from_str(std::hint::black_box(&json)).unwrap();
        }),
    );

    // Диск: отдельный временный файл, 300 итераций (SSD, NTFS).
    let path: PathBuf =
        std::env::temp_dir().join(format!("fiduce-bench-{}.json", std::process::id()));
    let storage = Storage::new(&path);
    let n = 300;
    add(
        "storage_save_atomic",
        n,
        measure(n, || {
            storage.save(std::hint::black_box(&demo)).unwrap();
        }),
    );
    let n = 1_000;
    add(
        "storage_load",
        n,
        measure(n, || {
            std::hint::black_box(storage.load().unwrap());
        }),
    );
    let n = 200;
    add(
        "commit_cycle_validate_eval_save",
        n,
        measure(n, || {
            let _ = validate_state(&demo);
            let _ = evaluate(&demo);
            storage.save(&demo).unwrap();
        }),
    );
    let _ = std::fs::remove_file(&path);
    let _ = std::fs::remove_file(path.with_extension("json.bak"));

    let report = serde_json::json!({
        "profile": "release",
        "note": "Одиночный поток, медиана по выборке; диск — системный SSD (TEMP)",
        "benchmarks": out
    });
    let out_path = PathBuf::from("docs/reports/perf_core.json");
    if let Some(parent) = out_path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    std::fs::write(
        &out_path,
        serde_json::to_string_pretty(&report).unwrap() + "\n",
    )
    .unwrap();
    for row in report["benchmarks"].as_array().unwrap() {
        println!(
            "{:34} median={:>9.2} µs  p95={:>9.2} µs  p99={:>9.2} µs  {:>9} оп/с",
            row["benchmark"].as_str().unwrap(),
            row["median_us"].as_f64().unwrap(),
            row["p95_us"].as_f64().unwrap(),
            row["p99_us"].as_f64().unwrap(),
            row["ops_per_sec"].as_f64().unwrap() as u64
        );
    }
}
