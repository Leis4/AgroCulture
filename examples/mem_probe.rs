//! Замер памяти Rust-ядра по этапам (Windows Process Memory Counters).
//!
//! Запуск: cargo run --release --example mem_probe
//! Отчёт:  docs/reports/memory_rust.json
//!
//! Показывает, сколько занимает модель ML (OnceLock), состояние на 1000/10000
//! полей и производный результат evaluate до освобождения.

use agro_calculator::core::engine::evaluate;
use agro_calculator::core::ml::classify;
use agro_calculator::core::model::{Field, State};
use std::hint::black_box;
use std::path::PathBuf;

#[cfg(windows)]
#[repr(C)]
#[derive(Default)]
struct ProcessMemoryCounters {
    cb: u32,
    page_fault_count: u32,
    peak_working_set_size: usize,
    working_set_size: usize,
    quota_peak_paged_pool_usage: usize,
    quota_paged_pool_usage: usize,
    quota_peak_non_paged_pool_usage: usize,
    quota_non_paged_pool_usage: usize,
    pagefile_usage: usize,
    peak_pagefile_usage: usize,
}

#[cfg(windows)]
fn memory() -> (f64, f64, f64) {
    extern "system" {
        fn GetCurrentProcess() -> *mut std::ffi::c_void;
        fn K32GetProcessMemoryInfo(
            process: *mut std::ffi::c_void,
            counters: *mut ProcessMemoryCounters,
            cb: u32,
        ) -> i32;
    }
    let mut c = ProcessMemoryCounters::default();
    c.cb = std::mem::size_of::<ProcessMemoryCounters>() as u32;
    let ok = unsafe { K32GetProcessMemoryInfo(GetCurrentProcess(), &mut c, c.cb) };
    if ok == 0 {
        return (0.0, 0.0, 0.0);
    }
    let mb = |v: usize| (v as f64 / 1_048_576.0 * 100.0).round() / 100.0;
    (mb(c.working_set_size), mb(c.peak_working_set_size), mb(c.pagefile_usage))
}

#[cfg(not(windows))]
fn memory() -> (f64, f64, f64) {
    (0.0, 0.0, 0.0)
}

fn make_state(base: &State, count: usize) -> State {
    let mut big = State::demo();
    big.fields.clear();
    for i in 0..count {
        let mut f: Field = base.fields[i % 2].clone();
        f.id = (i + 1) as u64;
        f.name = format!("Поле {}", i + 1);
        big.fields.push(f);
    }
    big
}

fn main() {
    let mut stages = Vec::new();
    let mut record = |name: &str, extra: Option<usize>| {
        let (ws, peak, pagefile) = memory();
        stages.push(serde_json::json!({
            "stage": name,
            "working_set_mb": ws,
            "peak_working_set_mb": peak,
            "private_pagefile_mb": pagefile,
            "extra": extra
        }));
    };
    record("start", None);
    let demo = State::demo();
    record("state_demo_2_fields", None);
    let class = classify(black_box("сколько прибыли у первого поля"));
    black_box(class);
    record("ml_model_loaded", Some(130_893));
    let d2 = evaluate(black_box(&demo));
    black_box(&d2);
    record("evaluate_2_fields_held", None);
    drop(d2);
    let big1000 = make_state(&demo, 1_000);
    record("state_1000_fields", None);
    let d1000 = evaluate(black_box(&big1000));
    record("evaluate_1000_fields_held", Some(d1000.report.len()));
    drop(d1000);
    let big10000 = make_state(&demo, 10_000);
    record("state_10000_fields", None);
    let d10000 = evaluate(black_box(&big10000));
    record("evaluate_10000_fields_held", Some(d10000.fields.len()));
    drop(d10000);
    drop(big10000);
    drop(big1000);
    record("after_drop", None);

    let report = serde_json::json!({
        "process": "agro-mem-probe (release)",
        "cpu": std::env::var("PROCESSOR_IDENTIFIER").unwrap_or_default(),
        "note": "WorkingSet/PrivateBytes процесса после каждого этапа; модель ML инициализируется лениво через OnceLock",
        "stages": stages
    });
    let out = std::env::var("FIDUCE_MEM_OUT")
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from("docs/reports/memory_rust.json"));
    if let Some(p) = out.parent() {
        let _ = std::fs::create_dir_all(p);
    }
    std::fs::write(&out, serde_json::to_string_pretty(&report).unwrap() + "\n").unwrap();
    for s in report["stages"].as_array().unwrap() {
        println!(
            "{:30} WS={:>7.2} MB  peak={:>7.2} MB  private={:>7.2} MB",
            s["stage"].as_str().unwrap(),
            s["working_set_mb"].as_f64().unwrap(),
            s["peak_working_set_mb"].as_f64().unwrap(),
            s["private_pagefile_mb"].as_f64().unwrap()
        );
    }
}
