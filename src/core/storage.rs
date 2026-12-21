//! Локальное постоянное хранение состояния.
//!
//! Формат — версионированный JSON-снимок с атомарной записью
//! (tmp + rename) и резервной копией предыдущей версии.
//! Нет нативных зависимостей, файл переносим между Windows и Android,
//! миграции выполняются по schema_version.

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

/// Верхняя граница размера файла состояния / импорта (1 МиБ). Защищает от
/// случайного или намеренного переполнения памяти огромным JSON.
pub const MAX_STATE_BYTES: usize = 1024 * 1024;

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
    ///
    /// Если основной файл отсутствует или повреждён, используется резервная
    /// копия `.bak` (предыдущая успешно сохранённая версия). Если недоступны
    /// оба файла — возвращается ошибка основного файла.
    pub fn load(&self) -> Result<State, StorageError> {
        match self.load_primary() {
            Ok(state) => Ok(state),
            Err(primary) => self.load_backup().map_err(|_| primary),
        }
    }

    /// Загружает только основной файл, без обращения к резервной копии.
    fn load_primary(&self) -> Result<State, StorageError> {
        self.read_state_file(&self.path)
    }

    fn backup_path(&self) -> PathBuf {
        self.path.with_extension("json.bak")
    }

    /// Загружает резервную копию `.bak` (без fallback на основной файл).
    pub fn load_backup(&self) -> Result<State, StorageError> {
        self.read_state_file(&self.backup_path())
    }

    fn read_state_file(&self, path: &Path) -> Result<State, StorageError> {
        let meta = fs::metadata(path).map_err(|e| StorageError::Io(e.to_string()))?;
        if meta.len() as usize > MAX_STATE_BYTES {
            return Err(StorageError::Parse(format!(
                "файл больше {} КБ",
                MAX_STATE_BYTES / 1024
            )));
        }
        let text = fs::read_to_string(path).map_err(|e| StorageError::Io(e.to_string()))?;
        if text.len() > MAX_STATE_BYTES {
            return Err(StorageError::Parse("слишком большой объём данных".into()));
        }
        let state: State =
            serde_json::from_str(&text).map_err(|e| StorageError::Parse(e.to_string()))?;
        Ok(migrate(state))
    }

    /// Есть ли валидная резервная копия `.bak`.
    pub fn has_valid_backup(&self) -> bool {
        self.load_backup().is_ok()
    }

    /// Загружает состояние; при отсутствии файла возвращает учебный пример.
    pub fn load_or_demo(&self) -> State {
        self.load().unwrap_or_else(|_| State::demo())
    }

    /// Атомарно сохраняет состояние, оставляя .bak предыдущей версии.
    pub fn save(&self, state: &State) -> Result<(), StorageError> {
        let text =
            serde_json::to_string_pretty(state).map_err(|e| StorageError::Io(e.to_string()))?;
        if text.len() > MAX_STATE_BYTES {
            return Err(StorageError::Parse(format!(
                "состояние больше {} КБ и не сохранено",
                MAX_STATE_BYTES / 1024
            )));
        }
        self.write_atomic(&text)
    }

    fn write_atomic(&self, text: &str) -> Result<(), StorageError> {
        if let Some(parent) = self.path.parent() {
            if !parent.as_os_str().is_empty() {
                fs::create_dir_all(parent).map_err(|e| StorageError::Io(e.to_string()))?;
            }
        }
        let tmp = self.path.with_extension("json.tmp");
        let write_result = (|| -> Result<(), std::io::Error> {
            let mut f = fs::File::create(&tmp)?;
            f.write_all(text.as_bytes())?;
            f.sync_all()?;
            Ok(())
        })();
        if let Err(e) = write_result {
            let _ = fs::remove_file(&tmp);
            return Err(StorageError::Io(e.to_string()));
        }
        // Резервную копию делаем только из валидного основного файла и тоже
        // атомарно (tmp + rename), чтобы аварийное завершение не испортило
        // ни основной файл, ни предыдущую резервную копию.
        if self.path.exists() && self.load_primary().is_ok() {
            let bak = self.backup_path();
            let bak_tmp = self.path.with_extension("json.bak.tmp");
            let copied = fs::read(&self.path).ok().and_then(|bytes| {
                let mut f = fs::File::create(&bak_tmp).ok()?;
                f.write_all(&bytes).ok()?;
                f.sync_all().ok()?;
                Some(())
            });
            if copied.is_some() {
                if fs::rename(&bak_tmp, &bak).is_err() {
                    let _ = fs::remove_file(&bak_tmp);
                }
            } else {
                let _ = fs::remove_file(&bak_tmp);
            }
        }
        if let Err(e) = fs::rename(&tmp, &self.path) {
            // На Windows rename может не сработать, если файл занят другим
            // процессом; временный файл не оставляем, прежние данные целы.
            let _ = fs::remove_file(&tmp);
            return Err(StorageError::Io(e.to_string()));
        }
        Ok(())
    }

    /// Экспорт в читаемый JSON (для резервной копии).
    pub fn export(state: &State) -> Result<String, StorageError> {
        serde_json::to_string_pretty(state).map_err(|e| StorageError::Io(e.to_string()))
    }

    /// Импорт JSON с проверкой и миграцией. Возвращает ошибку для невалидных данных.
    pub fn import(json: &str) -> Result<State, StorageError> {
        Self::import_limited(json, MAX_STATE_BYTES)
    }

    /// Тот же импорт с явным лимитом размера (используется для тестов).
    pub fn import_limited(json: &str, max_bytes: usize) -> Result<State, StorageError> {
        if json.len() > max_bytes {
            return Err(StorageError::Parse(format!(
                "импорт больше {} КБ",
                max_bytes / 1024
            )));
        }
        let value: serde_json::Value =
            serde_json::from_str(json).map_err(|e| StorageError::Parse(e.to_string()))?;
        let object = value
            .as_object()
            .ok_or_else(|| StorageError::Parse("ожидался JSON-объект состояния".into()))?;
        if !object.get("fields").map(|v| v.is_array()).unwrap_or(false) {
            return Err(StorageError::Parse(
                "в импортируемом состоянии нет массива fields".into(),
            ));
        }
        let state: State =
            serde_json::from_value(value).map_err(|e| StorageError::Parse(e.to_string()))?;
        let state = migrate(state);
        validate_import(&state).map_err(StorageError::Invalid)?;
        Ok(state)
    }

    /// Если основной файл повреждён — сохраняет его копию для диагностики.
    pub fn preserve_corrupt(&self) -> Option<PathBuf> {
        if !self.path.exists() {
            return None;
        }
        if self.load_primary().is_ok() {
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
