//! Контрактные и регрессионные тесты вычислительного ядра.

use agro_calculator::core::advisor::{ask, civil_from_days, days_from_civil, iso_date_from_ms};
use agro_calculator::core::analytics::{field_breakdown, risks, sensitivity};
use agro_calculator::core::checks::three_checks;
use agro_calculator::core::economics::{farm_economics, field_economics};
use agro_calculator::core::engine::evaluate;
use agro_calculator::core::yield_model::{fmt_ru, round_to};
use agro_calculator::core::ml::{classify, model, model_samples, model_version, tokenize};
use agro_calculator::core::model::{Field, State, Task};
use agro_calculator::core::analytics::report_text;
use agro_calculator::core::storage::{migrate, Storage};
use agro_calculator::core::analytics::{add_task, delete_task, tasks_for_field, toggle_task};
use agro_calculator::core::validation::{validate_field, validate_import, validate_state};
use agro_calculator::core::yield_model::{calc_field, yield_per_hectare};
use std::fs;
use std::path::PathBuf;
use std::time::{SystemTime, UNIX_EPOCH};

fn tmp_path(name: &str) -> PathBuf {
    let ts = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_nanos();
    std::env::temp_dir().join(format!("fiduce-test-{name}-{ts}.json"))
}

fn approx(a: f64, b: f64, eps: f64) -> bool {
    (a - b).abs() <= eps
}

// ---------- Проверка №1 ----------

#[test]
fn check1_two_fields_different_crops() {
    let s = State::demo();
    let a = calc_field(&s.fields[0], 1.0);
    let b = calc_field(&s.fields[1], 1.0);
    assert!(approx(a.y, 4.3, 1e-12));
    assert!(approx(a.t, 516.0, 1e-9));
    assert!(approx(b.y, 3.05, 1e-12));
    assert!(approx(b.t, 244.0, 1e-9));
    let total = farm_economics(&s.fields, 1.0);
    assert!(approx(total.t, 760.0, 1e-9));
    assert!(approx(total.a, 200.0, 1e-12));
    assert!(approx(total.y, 3.8, 1e-12));
    assert!(approx(total.r, 16_064_000.0, 1e-6));
    assert!(approx(total.c, 8_880_000.0, 1e-6));
    assert!(approx(total.p, 7_184_000.0, 1e-6));
    let checks = three_checks(&s);
    assert!(
        checks[0].ok,
        "проверка №1 должна проходить: {:?}",
        checks[0]
    );
    assert_eq!(checks[0].id, "two_fields");
    assert_eq!(checks[0].actual, "760 т; 2 культуры");
}

// ---------- Проверка №2 ----------

#[test]
fn check2_area_doubling_keeps_yield_and_doubles_volume() {
    let s = State::demo();
    let c2 = three_checks(&s).remove(1);
    assert!(c2.ok, "проверка №2 должна проходить: {:?}", c2);
    assert_eq!(c2.input, "120 → 240 га");
    assert_eq!(c2.expected, "4,3 т/га; 1\u{00A0}032 т");
    assert_eq!(c2.actual, c2.expected);

    let mut fields = s.fields.clone();
    fields[0].area = 240.0;
    let f0 = calc_field(&fields[0], 1.0);
    assert!(approx(f0.y, 4.3, 1e-12));
    assert!(approx(f0.t, 1032.0, 1e-9));
    let total = farm_economics(&fields, 1.0);
    assert!(approx(total.t, 1276.0, 1e-9));
}

// ---------- Проверка №3 ----------

#[test]
fn check3_missing_factor_defaults_to_one_and_warns() {
    let s = State::demo();
    let c3 = three_checks(&s).remove(2);
    assert!(c3.ok);
    assert_eq!(c3.actual, "Почва: отсутствует; принято 1,00");

    let mut f = s.fields[0].clone();
    f.soil = None;
    let r = calc_field(&f, 1.0);
    assert!(r.missing.contains(&"soil".to_string()));
    assert!(approx(r.y, 4.3, 1e-12));
    assert!(approx(r.t, 516.0, 1e-9));
    let issues = validate_field(&f);
    assert!(issues
        .iter()
        .any(|i| i.code == "missing_factor" && i.severity == "warning"));
    let d = evaluate(&s);
    assert!(d.limitations.contains("калибр"));
}

#[test]
fn limitations_lists_missing_factors() {
    let mut s = State::demo();
    s.fields[1].weather = None;
    s.fields[1].seed = None;
    let d = evaluate(&s);
    assert!(d.limitations.contains("Южное поле (2)"));
    assert!(d.limitations.contains("Принято 1,00"));
    assert!(d.fields["2"]["1"].missing.contains(&"weather".to_string()));
    assert!(d.fields["2"]["1"].missing.contains(&"seed".to_string()));
}

// ---------- Отрицательные значения, нули, экстремумы, округление ----------

#[test]
fn negative_values_are_errors_and_clamped_in_calc() {
    let mut f = State::demo().fields[0].clone();
    f.area = -10.0;
    f.base = -5.0;
    f.price = -1.0;
    f.cost = -2.0;
    let codes: Vec<String> = validate_field(&f).into_iter().map(|i| i.code).collect();
    assert!(codes.contains(&"negative_area".into()));
    assert!(codes.contains(&"negative_base".into()));
    assert!(codes.contains(&"negative_price".into()));
    assert!(codes.contains(&"negative_cost".into()));
    let y = calc_field(&f, 1.0);
    assert_eq!(y.y, 0.0);
    assert_eq!(y.t, 0.0);
    let e = field_economics(&f, 1.0);
    assert_eq!(e.revenue, 0.0);
    assert_eq!(e.cost, 0.0);
}

#[test]
fn zero_area_yields_zero_volume_and_zero_average() {
    let mut s = State::demo();
    for f in &mut s.fields {
        f.area = 0.0;
    }
    let e = farm_economics(&s.fields, 1.0);
    assert_eq!(e.t, 0.0);
    assert_eq!(e.a, 0.0);
    assert_eq!(e.y, 0.0);
    assert!(validate_field(&s.fields[0])
        .iter()
        .any(|i| i.code == "zero_area"));
}

#[test]
fn extreme_parameters_are_flagged() {
    let mut f = State::demo().fields[0].clone();
    f.base = 100.0;
    f.area = 1_000_000.0;
    f.weather = Some(5.0);
    let issues = validate_field(&f);
    let codes: Vec<String> = issues.iter().map(|i| i.code.clone()).collect();
    assert!(codes.contains(&"extreme_base".into()));
    assert!(codes.contains(&"extreme_area".into()));
    assert!(codes.contains(&"extreme_factor".into()));
    assert!(issues
        .iter()
        .any(|i| i.code == "extreme_factor" && i.severity == "error"));
    // Экстремальные, но конечные значения не приводят к NaN/inf.
    let y = calc_field(&f, 1.0);
    assert!(y.y.is_finite() && y.t.is_finite());
}

#[test]
fn ndvi_must_be_in_range() {
    let mut f = State::demo().fields[0].clone();
    f.ndvi = Some(1.5);
    assert!(validate_field(&f).iter().any(|i| i.code == "ndvi_range"));
    f.ndvi = Some(0.72);
    assert!(!validate_field(&f).iter().any(|i| i.code == "ndvi_range"));
}

#[test]
fn field_readings_and_checklist_survive_state_round_trip() {
    let mut value = serde_json::to_value(State::demo()).unwrap();
    value["fields"][0]["moisture"] = serde_json::json!(0);
    value["fields"][1].as_object_mut().unwrap().remove("moisture");
    value["tasks"][0]["field_id"] = serde_json::json!(1);
    value["tasks"][0]["checklist_action"] = serde_json::json!("Повторить замер влажности почвы");
    value["chat"] = serde_json::json!([
        {"q": "Чек-лист", "a": "Уточните поле", "awaiting_field": true},
        {"q": "Поле 1", "a": "Чек-лист готов", "task_ids": [value["tasks"][0]["id"].clone()]}
    ]);
    let state: State = serde_json::from_value(value).unwrap();
    assert_eq!(state.fields[0].moisture, Some(0.0));
    assert_eq!(state.fields[1].moisture, None);
    assert_eq!(state.chat[0].awaiting_field, Some(true));
    assert_eq!(state.chat[1].task_ids, vec![state.tasks[0].id]);
    assert!(state.tasks[0].checklist_action.is_some());
    let round_trip: State = serde_json::from_str(&serde_json::to_string(&state).unwrap()).unwrap();
    assert_eq!(round_trip, state);
}

#[test]
fn rounding_and_formatting() {
    assert_eq!(fmt_ru(760.0, 2), "760");
    assert_eq!(fmt_ru(1032.0, 2), "1\u{00A0}032");
    assert_eq!(fmt_ru(7_184_000.0, 2), "7\u{00A0}184\u{00A0}000");
    assert_eq!(fmt_ru(3.8, 2), "3,8");
    assert_eq!(fmt_ru(4.3, 2), "4,3");
    assert_eq!(fmt_ru(3.05, 2), "3,05");
    assert_eq!(fmt_ru(-2.5, 2), "-2,5");
    assert_eq!(fmt_ru(0.0, 2), "0");
    assert_eq!(round_to(2.345, 2), 2.35);
    assert_eq!(round_to(-2.345, 2), -2.35);
    assert!((120.0_f64 * 4.3 - 516.0).abs() < 1e-9);
}

// ---------- Сценарии и экономика ----------

#[test]
fn scenarios_match_prototype() {
    let s = State::demo();
    let bad = farm_economics(&s.fields, 0.8);
    let base = farm_economics(&s.fields, 1.0);
    let good = farm_economics(&s.fields, 1.15);
    assert!(approx(bad.t, 608.0, 1e-9));
    assert!(approx(base.t, 760.0, 1e-9));
    assert!(approx(good.t, 874.0, 1e-9));
    assert_eq!(fmt_ru(bad.t, 2), "608");
    assert_eq!(fmt_ru(good.t, 2), "874");
    let d = evaluate(&s);
    assert_eq!(d.scenarios.len(), 5);
    assert!(approx(d.scenarios["0.65"].t, 494.0, 1e-9));
    assert!(approx(d.scenarios["0.8"].t, 608.0, 1e-9));
    assert!(approx(d.scenarios["1"].t, 760.0, 1e-9));
    assert!(approx(d.scenarios["1.15"].t, 874.0, 1e-9));
    assert!(approx(d.scenarios["1.3"].t, 988.0, 1e-9));
    let scenario_names: Vec<&str> = d.scenarios.keys().map(|k| agro_calculator::core::engine::scenario_name(k.parse().unwrap())).collect();
    assert!(scenario_names.contains(&"Засушливый"));
    assert!(scenario_names.contains(&"Оптимистичный"));
}

#[test]
fn economics_fixed_cost_profitability_and_zero_cost() {
    let mut f = State::demo().fields[0].clone();
    f.fixed_cost = 100_000.0;
    let e = field_economics(&f, 1.0);
    assert!(approx(e.revenue, 8_256_000.0, 1e-6));
    assert!(approx(e.cost, 120.0 * 42_000.0 + 100_000.0, 1e-6));
    assert!(approx(e.profit, e.revenue - e.cost, 1e-6));
    assert!(approx(e.profitability, e.profit / e.cost * 100.0, 1e-9));

    let mut zero = f.clone();
    zero.cost = 0.0;
    zero.fixed_cost = 0.0;
    let ez = field_economics(&zero, 1.0);
    assert_eq!(ez.cost, 0.0);
    assert_eq!(ez.profitability, 0.0);
    assert!(!ez.warnings.is_empty());
}

#[test]
fn economics_does_not_change_physical_yield() {
    let mut s = State::demo();
    let before = farm_economics(&s.fields, 1.0).t;
    s.fields[0].price = 99_000.0;
    s.fields[0].cost = 1.0;
    let after = farm_economics(&s.fields, 1.0).t;
    assert!(approx(before, after, 1e-12));
}

#[test]
fn sensitivity_is_ten_percent_for_multiplicative_factor() {
    let s = State::demo();
    let rows = sensitivity(&s.fields);
    assert_eq!(rows.len(), 8);
    for r in rows {
        assert!(approx(r.yield_minus_10, r.baseline_yield * 0.9, 1e-12));
        assert!(approx(r.yield_plus_10, r.baseline_yield * 1.1, 1e-12));
    }
}

#[test]
fn breakdown_chain_multiplies_to_final_yield() {
    let s = State::demo();
    let mut f = s.fields[0].clone();
    f.soil = Some(0.9);
    f.weather = Some(0.8);
    f.seed = Some(1.05);
    f.tech = Some(1.1);
    let b = field_breakdown(&f, 1.15);
    assert!(approx(b.final_yield, yield_per_hectare(&f, 1.15), 1e-12));
    let product: f64 = b.steps.iter().map(|s| s.effective).product();
    assert!(approx(b.base_yield * product, b.final_yield, 1e-12));
    assert_eq!(b.steps.len(), 5);
}

// ---------- Повторяемость и сериализация ----------

#[test]
fn calculations_are_repeatable() {
    let s = State::demo();
    let first = evaluate(&s);
    let json1 = serde_json::to_string(&first).unwrap();
    for _ in 0..200 {
        let again = evaluate(&s);
        assert_eq!(json1, serde_json::to_string(&again).unwrap());
    }
}

#[test]
fn derived_serialization_has_expected_shape() {
    let d = evaluate(&State::demo());
    let v = serde_json::to_value(&d).unwrap();
    assert_eq!(v["fields"]["1"]["1"]["y"], serde_json::json!(4.3));
    assert_eq!(v["fields"]["1"]["1"]["t"], serde_json::json!(516.0));
    assert_eq!(v["fields"]["1"]["1"]["missing"], serde_json::json!([]));
    assert_eq!(v["scenarios"]["1"]["t"], serde_json::json!(760.0));
    assert_eq!(v["scenarios"]["1"]["y"], serde_json::json!(3.8));
    let checks = v["checks"].as_array().unwrap();
    assert_eq!(checks.len(), 3);
    assert!(checks.iter().all(|c| c["ok"].as_bool().unwrap()));
    for key in [
        "yield", "weather", "soil", "money", "data", "list", "unknown",
    ] {
        assert!(v["advice"][key].is_string(), "нет advice[{key}]");
    }
    // Advice должны совпадать с текстами прототипа (визуальный регресс).
    assert!(v["advice"]["soil"]
        .as_str()
        .unwrap()
        .starts_with("Уточните влажность и агрохимический анализ почвы"));
    assert!(v["advice"]["money"]
        .as_str()
        .unwrap()
        .contains("16\u{00A0}064\u{00A0}000 ₽"));
    assert!(v["limitations"]
        .as_str()
        .unwrap()
        .contains("NDVI не входит в формулу"));
    assert!(v["report"]
        .as_str()
        .unwrap()
        .contains("FIDUCE AGRO — отчёт"));
    assert!(v["risks"]
        .as_array()
        .unwrap()
        .iter()
        .any(|r| r["code"] == "weather_sensitivity"));
}

#[test]
fn report_text_contains_checks_and_totals() {
    let text = report_text(&State::demo());
    assert!(text.contains("120 га; 4,3 т/га; 516 т"));
    assert!(text.contains("Всего: 760 т; средняя 3,8 т/га"));
    assert!(text.contains("Два участка и общий объём"));
    assert!(text.contains("пройдена"));
}

// ---------- ML ----------

#[test]
fn model_is_embedded_and_loaded() {
    assert!(model_samples() >= 1900, "samples={}", model_samples());
    assert_eq!(model_version(), 2);
    assert_eq!(model().dim, 2048);
    assert_eq!(model().classes.len(), 8);
    assert_eq!(model().idf.len(), model().dim);
    assert_eq!(model().coef.len(), model().classes.len());
    assert_eq!(
        tokenize("Сколько УРОЖАЯ, ёлка!"),
        vec!["сколько", "урожая", "елка"]
    );
}

#[test]
fn ml_intents_are_classified() {
    let cases = [
        ("сколько урожая", "yield"),
        ("какая выручка", "money"),
        ("что будет при засухе", "weather"),
        ("нужен анализ почвы", "soil"),
        ("покажи задачи", "list"),
        ("откуда данные", "data"),
        ("Запиши задачу: проверить влажность поля 2", "task"),
        ("абракадабра квантовая сингулярность", "unknown"),
    ];
    for (q, expected) in cases {
        assert_eq!(classify(q).intent, expected, "запрос: {q}");
    }
}

// ---------- Советник ----------

fn demo_ask(q: &str) -> agro_calculator::core::advisor::AdvisorReply {
    ask(&State::demo(), q, 1_766_000_000_000)
}

#[test]
fn advisor_task_parses_due_date_priority_and_field() {
    let now = 1_766_000_000_000u64;
    let today = iso_date_from_ms(now);
    let d = now / 86_400_000;
    let (y, m, day) = civil_from_days(d as i64 + 1);
    let tomorrow = format!("{:04}-{:02}-{:02}", y, m, day);
    assert_eq!(days_from_civil(y, m, day), d as i64 + 1);

    let r = ask(
        &State::demo(),
        "Запиши задачу: срочно проверить влажность почвы поля 2 завтра",
        now,
    );
    assert!(r.task_added);
    assert_eq!(r.intent, "task");
    let task = r.state.tasks.last().unwrap();
    assert_eq!(task.text, "проверить влажность почвы поля 2");
    assert_eq!(task.due.as_deref(), Some(tomorrow.as_str()));
    assert_eq!(task.priority.as_deref(), Some("high"));
    assert_eq!(task.field_id, Some(2));
    assert_eq!(r.state.tasks.len(), 4);
    assert!(r.answer.contains("Записал задачу"));
    assert!(r.answer.contains("поле «Южное поле»"));
    assert_ne!(today, tomorrow);
}

#[test]
fn advisor_task_simple_matches_prototype() {
    let r = demo_ask("Запиши задачу: проверить влажность поля 2");
    assert!(r.task_added);
    let task = r.state.tasks.last().unwrap();
    assert_eq!(task.text, "проверить влажность поля 2");
    assert!(r
        .state
        .tasks
        .iter()
        .any(|t| t.text == "проверить влажность поля 2"));
    assert_eq!(
        r.answer,
        "Записал задачу: проверить влажность поля 2 — поле «Южное поле»"
    );
}

#[test]
fn advisor_area_change_uses_rust_math() {
    let r = demo_ask("Сколько урожая получим при увеличении площади до 240 гектаров?");
    assert_eq!(r.intent, "area_change");
    assert!(r.answer.contains("1\u{00A0}276 т"));
    assert!(r.answer.contains("1\u{00A0}032 т"));
    assert!(r.answer.contains("4,3 т/га"));
    assert!(
        !r.answer.contains("1\u{00A0}276 т вместо 1\u{00A0}276 т"),
        "должно быть реальное изменение"
    );
}

#[test]
fn advisor_area_change_second_field() {
    let r = demo_ask("Что будет если увеличить площадь второго поля до 160 га?");
    assert_eq!(r.intent, "area_change");
    assert!(r.answer.contains("Южное поле"));
    // 80 -> 160 га: сбор поля 488 т вместо 244 т, хозяйство 1004 т вместо 760 т.
    assert!(r.answer.contains("488 т"));
    assert!(r.answer.contains("1\u{00A0}004 т"));
}

#[test]
fn advisor_weather_change_simulates_coefficient() {
    let r = demo_ask("Что произойдёт при уменьшении осадков на 20%?");
    assert_eq!(r.intent, "weather_change");
    assert!(r.answer.contains("−20%"));
    assert!(r.answer.contains("608 т"));
    assert!(r.answer.contains("760 т"));
    assert!(r.answer.contains("реальные метеоданные не загружаются"));
}

#[test]
fn advisor_explains_field_drop_and_missing_data() {
    let mut s = State::demo();
    s.fields[1].weather = None;
    let r = ask(&s, "Почему снизился прогноз второго поля?", 0);
    assert_eq!(r.intent, "explain");
    assert!(r.answer.contains("Южное поле"));
    assert!(r.answer.contains("Подсолнечник"));
    assert!(r.answer.contains("Нет исходных данных: погода"));
    assert!(r.answer.contains("195,2 т"));
}

#[test]
fn advisor_reports_risks_and_limitations() {
    let mut s = State::demo();
    s.fields[0].soil = None;
    let r = ask(&s, "Какие риски и ограничения?", 0);
    assert_eq!(r.intent, "risks");
    assert!(r.answer.contains("нет данных"));
    assert!(r.answer.contains("калибровки"));
}

#[test]
fn advisor_ml_fallback_and_history_limit() {
    let r = demo_ask("какая выручка");
    assert_eq!(r.intent, "money");
    assert!(r.answer.contains("16\u{00A0}064\u{00A0}000 ₽"));
    assert_eq!(r.state.chat.len(), 1);
    assert_eq!(r.state.chat[0].q, "какая выручка");

    let mut s = State::demo();
    for i in 0..70 {
        s = ask(&s, &format!("какая выручка {i}"), 0).state;
    }
    assert_eq!(s.chat.len(), 60);
    assert_eq!(s.chat.last().unwrap().q, "какая выручка 69");
}

#[test]
fn advisor_unknown_and_task_prefix_edge_cases() {
    let r = demo_ask("абракадабра квантовая сингулярность");
    assert_eq!(r.intent, "unknown");
    assert!(r.answer.contains("локальный помощник"));

    let r = demo_ask("Запиши задачу: проверить влажность почвы");
    assert!(r.task_added);
    assert_eq!(
        r.state.tasks.last().unwrap().text,
        "проверить влажность почвы"
    );

    let r = demo_ask("Напомни мне завтра подготовить отчёт");
    assert!(r.task_added);
    assert_eq!(r.state.tasks.last().unwrap().text, "подготовить отчёт");
    assert!(r.state.tasks.last().unwrap().due.is_some());

    let r = demo_ask("Запиши задачу: проверить влажность 23.12.2026");
    assert!(r.task_added);
    assert_eq!(
        r.state.tasks.last().unwrap().due.as_deref(),
        Some("2026-12-23")
    );
    assert_eq!(r.state.tasks.last().unwrap().text, "проверить влажность");
}

// ---------- Задачи ----------

#[test]
fn task_crud_and_field_filter() {
    let mut s = State::demo();
    let id = add_task(&mut s, "  полить поле  ", 0).unwrap();
    assert_eq!(s.tasks.len(), 4);
    assert_eq!(s.tasks.last().unwrap().text, "полить поле");
    assert!(add_task(&mut s, "   ", 0).is_none());
    assert!(toggle_task(&mut s, id));
    assert!(s.tasks.last().unwrap().done);
    s.tasks.last_mut().unwrap().field_id = Some(1);
    assert_eq!(tasks_for_field(&s, 1).len(), 1);
    assert!(delete_task(&mut s, id));
    assert!(!delete_task(&mut s, id));
}

// ---------- Хранение и миграции ----------

#[test]
fn storage_roundtrip_and_atomic_backup() {
    let path = tmp_path("roundtrip");
    let storage = Storage::new(&path);
    let s = State::demo();
    storage.save(&s).unwrap();
    assert!(path.exists());
    let loaded = storage.load().unwrap();
    assert_eq!(loaded.fields, s.fields);
    assert_eq!(loaded.tasks, s.tasks);
    assert_eq!(loaded.schema_version, Some(2));

    let mut changed = s.clone();
    changed.fields[0].area = 240.0;
    changed.name = "Тест".into();
    storage.save(&changed).unwrap();
    let bak = path.with_extension("json.bak");
    assert!(bak.exists());
    let loaded2 = storage.load().unwrap();
    assert_eq!(loaded2.name, "Тест");
    assert_eq!(loaded2.fields[0].area, 240.0);
    let _ = fs::remove_file(&path);
    let _ = fs::remove_file(&bak);
    let _ = fs::remove_file(path.with_extension("json.tmp"));
}

#[test]
fn storage_missing_file_returns_demo_and_corrupt_is_preserved() {
    let path = tmp_path("missing");
    let storage = Storage::new(&path);
    assert_eq!(storage.load_or_demo().fields[0].area, 120.0);
    fs::write(&path, "{broken json").unwrap();
    assert!(storage.load().is_err());
    let preserved = storage.preserve_corrupt();
    assert!(preserved.is_some());
    assert_eq!(storage.load_or_demo().fields.len(), 2);
    let _ = fs::remove_file(&path);
    if let Some(p) = preserved {
        let _ = fs::remove_file(p);
    }
}

#[test]
fn migration_from_v1_adds_schema_and_defaults() {
    let mut v1: serde_json::Value = serde_json::to_value(State::demo()).unwrap();
    v1.as_object_mut().unwrap().remove("schema_version");
    v1["fields"][0]
        .as_object_mut()
        .unwrap()
        .remove("fixed_cost");
    let parsed: State = serde_json::from_value(v1).unwrap();
    // Отсутствующие поля получают безопасные значения по умолчанию.
    assert_eq!(parsed.fields[0].fixed_cost, 0.0);
    let migrated = migrate(parsed);
    assert_eq!(migrated.schema_version, Some(2));

    // Явная версия 1 тоже мигрирует до текущей схемы.
    let mut explicit: State = State::demo();
    explicit.schema_version = Some(1);
    explicit.fields[0].fixed_cost = -10.0;
    let migrated = migrate(explicit);
    assert_eq!(migrated.schema_version, Some(2));
    assert_eq!(migrated.fields[0].fixed_cost, 0.0);
}

#[test]
fn import_export_validates_backup() {
    let s = State::demo();
    let json = Storage::export(&s).unwrap();
    let back = Storage::import(&json).unwrap();
    assert_eq!(back.fields, s.fields);

    assert!(Storage::import("{not json").is_err());

    let mut bad = s.clone();
    bad.fields[0].area = -5.0;
    let bad_json = serde_json::to_string(&bad).unwrap();
    assert!(Storage::import(&bad_json).is_err());
    assert!(validate_import(&bad).is_err());

    let mut empty = s.clone();
    empty.fields.clear();
    assert!(validate_import(&empty).is_err());
    assert!(validate_state(&empty).iter().any(|i| i.code == "no_fields"));
}

#[test]
fn state_json_roundtrip_keeps_empty_coefficients_as_empty_strings() {
    let mut s = State::demo();
    s.fields[0].soil = None;
    let value = serde_json::to_value(&s).unwrap();
    assert_eq!(value["fields"][0]["soil"], serde_json::json!(""));
    let _: State = serde_json::from_value(value).unwrap();
    let mut f: Field = serde_json::from_str(r#"{"id":1,"name":"X","crop":"Y","area":"50","base":"4,5","soil":"","weather":0.9,"price":"16000","cost":42000,"fixed_cost":0,"source":"s","ndvi":""}"#).unwrap();
    assert_eq!(f.area, 50.0);
    assert_eq!(f.base, 4.5);
    assert_eq!(f.soil, None);
    assert_eq!(f.weather, Some(0.9));
    assert_eq!(f.ndvi, None);
    assert_eq!(f.moisture, None);
    f.id = 2;
    let _ = f;
}

#[test]
fn risks_reflect_zero_cost_and_validation_errors() {
    let mut s = State::demo();
    s.fields[0].cost = 0.0;
    s.fields[0].fixed_cost = 0.0;
    let codes: Vec<String> = risks(&s).into_iter().map(|r| r.code).collect();
    assert!(codes.contains(&"zero_cost".to_string()));
    let _ = Task::default();
}

#[test]
fn profitability_advice_is_quantitative_and_actionable() {
    let s = State::demo();
    let r = ask(&s, "Как улучшить прибыльность?", 0);
    assert!(r.answer.contains("Прибыль хозяйства"));
    assert!(r.answer.contains("рентабельность к затратам"));
    assert!(r.answer.contains("Снизить затраты на 10%"));
    assert!(r.answer.contains("Повысить урожайность на 10%"));
    assert!(r.answer.contains("Повысить цену реализации на 5%"));
    assert!(r.answer.contains("Лучшее поле по прибыли"));
    assert!(r.answer.contains("Зона внимания"));
    assert!(r.answer.contains("Порядок действий"));
    assert!(!r.answer.contains("Учебная выручка"));
    assert!(r.answer.lines().count() >= 7);
}

#[test]
fn yield_advice_is_quantitative_and_actionable() {
    let s = State::demo();
    let r = ask(&s, "Какой прогноз урожая?", 0);
    assert!(r.answer.contains("Прогноз урожая"));
    assert!(r.answer.contains("Сценарии: неблагоприятный"));
    assert!(r.answer.contains("Поле «Северное поле»"));
    assert!(r.answer.contains("Что сделать"));
    assert!(r.answer.contains("проверить влажность"));

    let mut limited = State::demo();
    limited.fields[0].tech = Some(0.85);
    let r2 = ask(&limited, "Какой прогноз урожая?", 0);
    assert!(r2.answer.contains("Главный резерв — агротехника"));
    assert!(r2.answer.contains("+77,4 т"), "{}", r2.answer);
    assert!(r2.answer.contains("Потенциал при подтягивании"));

    let mut missing = State::demo();
    missing.fields[0].soil = None;
    let r3 = ask(&missing, "Какой прогноз урожая?", 0);
    assert!(r3.answer.contains("Нет данных: почва"));
}

#[test]
fn risk_advice_is_quantitative_and_actionable() {
    let mut s = State::demo();
    s.fields[0].tech = Some(0.65);
    let r = ask(&s, "Какие риски в хозяйстве?", 0);
    assert_eq!(r.intent, "risks");
    assert!(r.answer.contains("Оценка риска"));
    assert!(r.answer.contains("высоких: 1"), "{}", r.answer);
    assert!(r.answer.contains("• [высокий]"));
    assert!(r.answer.contains("При неблагоприятном сценарии прибыль"));
    assert!(r.answer.contains("минус 2"));
    assert!(r.answer.contains("Что сделать"));
    let d = evaluate(&s);
    assert!(d.advice["risks"].contains("Оценка риска"));
}

#[test]
fn two_fields_check_uses_independent_expected_total() {
    let s = State::demo();
    let c = agro_calculator::core::checks::check_two_fields(&s.fields);
    assert!(c.ok, "{c:?}");
    assert!(c.expected.contains("760"), "expected: {}", c.expected);
    assert!(c.actual.contains("760"), "actual: {}", c.actual);
    assert!(c.expected.contains("независимо"));
}

#[test]
fn regional_root_crops_are_not_flagged_as_grain_yields() {
    let mut f = State::demo().fields[0].clone();
    for (crop, base) in [("Картофель", 22.3), ("Сахарная свёкла", 47.7)] {
        f.crop = crop.into();
        f.base = base;
        assert!(!validate_field(&f).iter().any(|i| i.code == "extreme_base"));
    }
}
