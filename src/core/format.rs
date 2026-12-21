//! Форматирование чисел в стиле JS `toLocaleString('ru-RU')`
//! (неразрывный пробел между разрядами, запятая в дробной части).

pub fn fmt_ru(value: f64, max_digits: usize) -> String {
    if !value.is_finite() {
        return "0".into();
    }
    let negative = value < 0.0;
    let abs = value.abs();
    let rounded = format!("{:.*}", max_digits, abs);
    let (int_part, frac_part) = match rounded.split_once('.') {
        Some((i, f)) => (i, f.trim_end_matches('0')),
        None => (rounded.as_str(), ""),
    };
    let mut grouped = String::new();
    let len = int_part.len();
    for (i, ch) in int_part.chars().enumerate() {
        if i > 0 && (len - i) % 3 == 0 {
            grouped.push('\u{00A0}');
        }
        grouped.push(ch);
    }
    let is_zero = grouped.chars().all(|c| c == '0') && frac_part.is_empty();
    let mut out = String::new();
    if negative && !is_zero {
        out.push('-');
    }
    out.push_str(&grouped);
    if !frac_part.is_empty() {
        out.push(',');
        out.push_str(frac_part);
    }
    out
}

/// Округление до заданного числа знаков (полувверх для неотрицательных).
pub fn round_to(value: f64, digits: i32) -> f64 {
    if !value.is_finite() {
        return 0.0;
    }
    let m = 10f64.powi(digits);
    (value * m).round() / m
}
