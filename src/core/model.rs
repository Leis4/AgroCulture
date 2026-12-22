//! Модель данных, совместимая с форматом состояния прототипа Fiduce Agro.

use serde::de::{self, Visitor};
use serde::{Deserialize, Deserializer, Serialize, Serializer};
use std::fmt;

pub const SCHEMA_VERSION: u32 = 2;

/// Число, которое в JSON прототипа может быть числом, строкой числа,
/// пустой строкой или null (пустое значение = «нет данных»).
pub mod opt_num {
    use super::*;

    pub fn serialize<S: Serializer>(v: &Option<f64>, s: S) -> Result<S::Ok, S::Error> {
        match v {
            Some(x) if x.is_finite() => s.serialize_f64(*x),
            _ => s.serialize_str(""),
        }
    }

    pub fn deserialize<'de, D: Deserializer<'de>>(d: D) -> Result<Option<f64>, D::Error> {
        struct V;
        impl<'de> Visitor<'de> for V {
            type Value = Option<f64>;
            fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
                write!(f, "число, строка числа, пустая строка или null")
            }
            fn visit_none<E: de::Error>(self) -> Result<Self::Value, E> {
                Ok(None)
            }
            fn visit_unit<E: de::Error>(self) -> Result<Self::Value, E> {
                Ok(None)
            }
            fn visit_some<D2: Deserializer<'de>>(self, d: D2) -> Result<Self::Value, D2::Error> {
                d.deserialize_any(V)
            }
            fn visit_f64<E: de::Error>(self, v: f64) -> Result<Self::Value, E> {
                Ok(Some(v))
            }
            fn visit_i64<E: de::Error>(self, v: i64) -> Result<Self::Value, E> {
                Ok(Some(v as f64))
            }
            fn visit_u64<E: de::Error>(self, v: u64) -> Result<Self::Value, E> {
                Ok(Some(v as f64))
            }
            fn visit_str<E: de::Error>(self, v: &str) -> Result<Self::Value, E> {
                let t = v.trim().replace(',', ".");
                if t.is_empty() {
                    return Ok(None);
                }
                t.parse::<f64>().map(Some).map_err(E::custom)
            }
        }
        d.deserialize_any(V)
    }
}

/// Обычное число, принимающее также числовые строки (для импорта JSON).
pub mod any_f64 {
    use super::*;

    pub fn serialize<S: Serializer>(v: &f64, s: S) -> Result<S::Ok, S::Error> {
        s.serialize_f64(*v)
    }

    pub fn deserialize<'de, D: Deserializer<'de>>(d: D) -> Result<f64, D::Error> {
        struct V;
        impl<'de> Visitor<'de> for V {
            type Value = f64;
            fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
                write!(f, "число или строка числа")
            }
            fn visit_f64<E: de::Error>(self, v: f64) -> Result<Self::Value, E> {
                Ok(v)
            }
            fn visit_i64<E: de::Error>(self, v: i64) -> Result<Self::Value, E> {
                Ok(v as f64)
            }
            fn visit_u64<E: de::Error>(self, v: u64) -> Result<Self::Value, E> {
                Ok(v as f64)
            }
            fn visit_str<E: de::Error>(self, v: &str) -> Result<Self::Value, E> {
                let t = v.trim().replace(',', ".");
                if t.is_empty() {
                    return Ok(0.0);
                }
                t.parse::<f64>().map_err(E::custom)
            }
            fn visit_unit<E: de::Error>(self) -> Result<Self::Value, E> {
                Ok(0.0)
            }
            fn visit_none<E: de::Error>(self) -> Result<Self::Value, E> {
                Ok(0.0)
            }
        }
        d.deserialize_any(V)
    }
}

/// Поле хозяйства. Все коэффициенты безразмерные, урожайность — т/га,
/// площадь — га, цена — ₽/т, издержки — ₽/га.
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
#[serde(default)]
pub struct Field {
    pub id: u64,
    pub name: String,
    pub crop: String,
    #[serde(deserialize_with = "any_f64::deserialize")]
    pub area: f64,
    #[serde(deserialize_with = "any_f64::deserialize")]
    pub base: f64,
    #[serde(with = "opt_num")]
    pub soil: Option<f64>,
    #[serde(with = "opt_num")]
    pub weather: Option<f64>,
    #[serde(with = "opt_num")]
    pub seed: Option<f64>,
    #[serde(with = "opt_num")]
    pub tech: Option<f64>,
    #[serde(deserialize_with = "any_f64::deserialize")]
    pub price: f64,
    #[serde(deserialize_with = "any_f64::deserialize")]
    pub cost: f64,
    /// Постоянные затраты на поле за сезон, ₽ (по умолчанию 0).
    #[serde(deserialize_with = "any_f64::deserialize")]
    pub fixed_cost: f64,
    pub source: String,
    #[serde(with = "opt_num")]
    pub ndvi: Option<f64>,
    /// Влажность почвы в процентах от наименьшей влагоёмкости (НВ).
    #[serde(with = "opt_num")]
    pub moisture: Option<f64>,
}

impl Default for Field {
    fn default() -> Self {
        Field {
            id: 1,
            name: "Поле 1".into(),
            crop: "Пшеница озимая".into(),
            area: 50.0,
            base: 4.3,
            soil: None,
            weather: None,
            seed: None,
            tech: None,
            price: 16000.0,
            cost: 42000.0,
            fixed_cost: 0.0,
            source: "Региональный ориентир (уточните по анализам)".into(),
            ndvi: None,
            moisture: None,
        }
    }
}

/// Задача. Поля привязки к участку и чек-листу необязательны и
/// совместимы со старым форматом {id, text, done}.
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
#[serde(default)]
pub struct Task {
    pub id: u64,
    pub text: String,
    pub done: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub field_id: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub due: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub priority: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub checklist_action: Option<String>,
}

impl Default for Task {
    fn default() -> Self {
        Task {
            id: 1,
            text: String::new(),
            done: false,
            field_id: None,
            due: None,
            priority: None,
            checklist_action: None,
        }
    }
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq, Default)]
pub struct ChatMsg {
    pub q: String,
    pub a: String,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub task_ids: Vec<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub awaiting_field: Option<bool>,
}

/// Полное состояние приложения (совместимо с `fiduce-agro-v1` прототипа).
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
#[serde(default)]
pub struct State {
    pub fields: Vec<Field>,
    pub tasks: Vec<Task>,
    pub chat: Vec<ChatMsg>,
    pub season: i64,
    pub region: String,
    pub name: String,
    pub demo: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub schema_version: Option<u32>,
}

impl Default for State {
    fn default() -> Self {
        State::demo()
    }
}

impl State {
    pub fn demo() -> Self {
        State {
            fields: vec![
                Field {
                    id: 1,
                    name: "Северное поле".into(),
                    crop: "Пшеница озимая".into(),
                    area: 120.0,
                    base: 4.3,
                    soil: Some(1.0),
                    weather: Some(1.0),
                    seed: Some(1.0),
                    tech: Some(1.0),
                    price: 16000.0,
                    cost: 42000.0,
                    fixed_cost: 0.0,
                    source: "Контрольный пример (760 т, проверка формулы)".into(),
                    ndvi: None,
                    moisture: Some(68.0),
                },
                Field {
                    id: 2,
                    name: "Южное поле".into(),
                    crop: "Подсолнечник".into(),
                    area: 80.0,
                    base: 3.05,
                    soil: Some(1.0),
                    weather: Some(1.0),
                    seed: Some(1.0),
                    tech: Some(1.0),
                    price: 32000.0,
                    cost: 48000.0,
                    fixed_cost: 0.0,
                    source: "Контрольный пример (760 т, проверка формулы)".into(),
                    ndvi: None,
                    moisture: None,
                },
            ],
            tasks: vec![
                Task {
                    id: 1,
                    text: "Уточнить анализ почвы (поле 1)".into(),
                    done: true,
                    ..Task::default()
                },
                Task {
                    id: 2,
                    text: "Проверить влажность (поле 2)".into(),
                    done: false,
                    ..Task::default()
                },
                Task {
                    id: 3,
                    text: "Подготовить отчёт".into(),
                    done: false,
                    ..Task::default()
                },
            ],
            chat: vec![],
            season: 2026,
            region: "Краснодарский край".into(),
            name: "Галеев Султан".into(),
            demo: true,
            schema_version: Some(SCHEMA_VERSION),
        }
    }
}
