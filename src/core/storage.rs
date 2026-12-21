//! Локальное постоянное хранение состояния.
//!
//! Формат — версионированный JSON-снимок с атомарной записью
//! (tmp + rename) и резервной копией предыдущей версии.
//! Выбор обоснован в docs/adr/0001-storage.md: нет нативных зависимостей,
//! файл переносим между Windows и Android, миграции по schema_version.

use crate::core::model::{State, SCHEMA_VERSION};
use crate::core::validation::{validate_import, Issue};
use std::fmt;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

#[derive(Debug)]
pub enum StorageError {
    Io(String),
    Parse(String),
    Invalid(Vec<Issue>),
}

impl fmt::Display for StorageError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            StorageError::Io(e) => write!(f, "Ошибка хранилища: {e}"),
            StorageError::Parse(e) => write!(f, "Файл данных повреждён: {e}"),
            StorageError::Invalid(issues) => {
                let text: Vec<String> = issues.iter().map(|i| i.message.clone()).collect();
                write!(f, "Некорректные данные: {}", text.join("; "))
            }
        }
    }
}

impl std::error::Error for StorageError {}

#[derive(Clone, Debug)]
pub struct Storage {
    path: PathBuf,
}

impl Storage {
    pub fn new(path: impl Into<PathBuf>) -> Self {
        Storage { path: path.into() }
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    /// Загружает состояние и применяет миграции схемы.
    pub fn load(&self) -> Result<State, StorageError> {
        let text = fs::read_to_string(&self.path).map_err(|e| StorageError::Io(e.to_string()))?;
        let state: State = serde_json::from_str(&text).map_err(|e| StorageError::Parse(e.to_string()))?;
        Ok(migrate(state))
    }

    /// Загружает состояние; при отсутствии файла возвращает учебный пример.
    pub fn load_or_demo(&self) -> State {
        match self.load() {
            Ok(s) => s,
            Err(_) => State::demo(),
        }
    }

    /// Атомарно сохраняет состояние, оставляя .bak предыдущей версии.
    pub fn save(&self, state: &State) -> Result<(), StorageError> {
        let text = serde_json::to_string_pretty(state).map_err(|e| StorageError::Io(e.to_string()))?;
        self.write_atomic(&text)
    }

    fn write_atomic(&self, text: &str) -> Result<(), StorageError> {
        if let Some(parent) = self.path.parent() {
            if !parent.as_os_str().is_empty() {
                fs::create_dir_all(parent).map_err(|e| StorageError::Io(e.to_string()))?;
            }
        }
        let tmp = self.path.with_extension("json.tmp");
        {
            let mut f = fs::File::create(&tmp).map_err(|e| StorageError::Io(e.to_string()))?;
            f.write_all(text.as_bytes()).map_err(|e| StorageError::Io(e.to_string()))?;
            f.sync_all().map_err(|e| StorageError::Io(e.to_string()))?;
        }
        if self.path.exists() {
            let bak = self.path.with_extension("json.bak");
            let _ = fs::copy(&self.path, &bak);
        }
        fs::rename(&tmp, &self.path).map_err(|e| StorageError::Io(e.to_string()))?;
        Ok(())
    }

    /// Экспорт в читаемый JSON (для резервной копии).
    pub fn export(state: &State) -> Result<String, StorageError> {
        serde_json::to_string_pretty(state).map_err(|e| StorageError::Io(e.to_string()))
    }

    /// Импорт JSON с проверкой и миграцией. Возвращает ошибку для невалидных данных.
    pub fn import(json: &str) -> Result<State, StorageError> {
        let state: State = serde_json::from_str(json).map_err(|e| StorageError::Parse(e.to_string()))?;
        let state = migrate(state);
        validate_import(&state).map_err(StorageError::Invalid)?;
        Ok(state)
    }

    /// Если основной файл повреждён — сохраняет его копию для диагностики.
    pub fn preserve_corrupt(&self) -> Option<PathBuf> {
        if !self.path.exists() {
            return None;
        }
        if self.load().is_ok() {
            return None;
        }
        let ts = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0);
        let dst = self.path.with_extension(format!("corrupt-{ts}.json"));
        fs::copy(&self.path, &dst).ok()?;
        Some(dst)
    }
}

/// Миграции схемы состояния.
pub fn migrate(mut state: State) -> State {
    let version = state.schema_version.unwrap_or(1);
    if version < 2 {
        for f in &mut state.fields {
            if !f.fixed_cost.is_finite() || f.fixed_cost < 0.0 {
                f.fixed_cost = 0.0;
            }
        }
        if state.name.trim().is_empty() {
            state.name = "Пользователь".into();
        }
    }
    state.schema_version = Some(SCHEMA_VERSION);
    state
}
