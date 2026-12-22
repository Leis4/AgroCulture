//! Модули вычислительного ядра Fiduce Agro.
//!
//! Форматирование и сценарии — в `yield_model`/`engine`, задачи и
//! текстовый отчёт — в `analytics`.

pub mod advisor;
pub mod analytics;
pub mod checks;
pub mod economics;
pub mod engine;
pub mod knowledge;
pub use crate::llm_runtime as llm;
pub mod ml;
pub mod model;
pub mod storage;
pub mod validation;
pub mod yield_model;
