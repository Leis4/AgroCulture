//! Погодные сценарии сезона (учебные сценарные допущения прототипа).

/// (название, множитель, цвет в интерфейсе)
pub const SCENARIOS: [(&str, f64, &str); 3] = [
    ("Неблагоприятный", 0.8, "#b3c5a9"),
    ("Базовый", 1.0, "#17723e"),
    ("Благоприятный", 1.15, "#76a96a"),
];

pub const BAD: f64 = 0.8;
pub const BASE: f64 = 1.0;
pub const GOOD: f64 = 1.15;

/// Ключ сценария для JSON (совпадает с JS `String(number)`).
pub fn scenario_key(k: f64) -> String {
    format!("{}", k)
}

/// Название сценария по множителю.
pub fn scenario_name(k: f64) -> &'static str {
    SCENARIOS
        .iter()
        .find(|(_, m, _)| (*m - k).abs() < 1e-12)
        .map(|(n, _, _)| *n)
        .unwrap_or("Сценарий")
}
