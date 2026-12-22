//! Fiduce Agro / AgroCulture — вычислительное ядро.
//!
//! Ядро не зависит от GUI и платформы: его используют Windows-приложение
//! (Tauri/WebView2), CLI и будущая Android-сборка.

pub mod llm_runtime;
pub mod core;
pub mod ui;

pub use core::advisor::{ask, AdvisorReply};
pub use core::engine::{evaluate, EngineDerived};
pub use core::model::{Field, State, Task};
pub use core::storage::Storage;
