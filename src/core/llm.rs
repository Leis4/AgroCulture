//! Локальная LLM Fiduce Intelligence: бизнес-логика без `unsafe`.
//!
//! Контракт: типизированные инструменты ядра + локальная модель llama.cpp
//! (FFI-граница в `crate::llm_runtime`). При отсутствии модели работает
//! мгновенный детерминированный fallback советника.

pub use crate::llm_runtime::*;
