//! Fiduce Agro — Windows-приложение (Tauri 2 + WebView2).
//! Вся математика, ML, задачи и хранение выполняются в Rust-ядре.

use agro_calculator::core::advisor::{ask, Entity};
use agro_calculator::core::engine::{evaluate, EngineDerived};
use agro_calculator::core::llm;
use agro_calculator::core::ml::{model_samples, model_version, Classification};
use agro_calculator::core::model::State;
use agro_calculator::core::storage::Storage;
use serde::Serialize;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use tauri::{Emitter, Manager};

static LLM_ACTIVE: AtomicBool = AtomicBool::new(false);

struct LlmBusyGuard;

impl Drop for LlmBusyGuard {
    fn drop(&mut self) {
        LLM_ACTIVE.store(false, Ordering::SeqCst);
    }
}

fn ensure_state_unlocked() -> Result<(), String> {
    if LLM_ACTIVE.load(Ordering::SeqCst) {
        Err("Дождитесь завершения ответа LLM или остановите генерацию".into())
    } else {
        Ok(())
    }
}

#[derive(Serialize)]
struct Loaded {
    state: State,
    derived: EngineDerived,
}

#[derive(Serialize)]
struct AskResponse {
    state: State,
    answer: String,
    intent: String,
    tool: String,
    task_added: bool,
    derived: EngineDerived,
    classification: Option<Classification>,
    entities: Vec<Entity>,
    clarification: bool,
    source: Option<String>,
}

#[derive(Serialize)]
struct AppInfo {
    name: String,
    version: String,
    model_samples: usize,
    model_version: u32,
    storage_path: String,
    runtime: String,
    llm_available: bool,
    llm_loaded: bool,
    llm_model_dir: Option<String>,
}

fn storage_path(app: &tauri::AppHandle) -> PathBuf {
    app.path()
        .app_data_dir()
        .unwrap_or_else(|_| std::env::temp_dir().join("FiduceAgro"))
        .join("state.json")
}

fn storage_for(app: &tauri::AppHandle) -> Storage {
    let path = storage_path(app);
    let storage = Storage::new(&path);
    // Повреждённый файл не удаляем: сохраняем копию рядом для диагностики.
    let _ = storage.preserve_corrupt();
    storage
}

fn loaded(state: State) -> Loaded {
    let derived = evaluate(&state);
    Loaded { state, derived }
}

#[tauri::command]
fn load_state(app: tauri::AppHandle) -> Result<Loaded, String> {
    let storage = storage_for(&app);
    storage.preserve_corrupt();
    let state = storage.load_or_demo();
    Ok(loaded(state))
}

#[tauri::command]
fn evaluate_state(state: State) -> EngineDerived {
    evaluate(&state)
}

#[tauri::command]
fn commit_state(app: tauri::AppHandle, state: State) -> Result<Loaded, String> {
    ensure_state_unlocked()?;
    let storage = storage_for(&app);
    storage.save(&state).map_err(|e| e.to_string())?;
    Ok(loaded(state))
}

#[tauri::command]
fn ask_advisor(
    app: tauri::AppHandle,
    state: State,
    question: String,
) -> Result<AskResponse, String> {
    ensure_state_unlocked()?;
    let reply = ask(&state, &question, 0);
    let storage = storage_for(&app);
    storage.save(&reply.state).map_err(|e| e.to_string())?;
    let derived = evaluate(&reply.state);
    Ok(AskResponse {
        state: reply.state,
        answer: reply.answer,
        intent: reply.intent,
        tool: reply.tool,
        task_added: reply.task_added,
        derived,
        classification: reply.classification,
        entities: reply.entities,
        clarification: reply.clarification,
        source: reply.source,
    })
}

#[tauri::command]
async fn ask_advisor_llm(
    app: tauri::AppHandle,
    window: tauri::WebviewWindow,
    state: State,
    question: String,
    request_id: Option<String>,
) -> Result<AskResponse, String> {
    if LLM_ACTIVE
        .compare_exchange(false, true, Ordering::SeqCst, Ordering::SeqCst)
        .is_err()
    {
        return Err("Генерация уже выполняется".into());
    }
    let _busy = LlmBusyGuard;
    let rid = request_id.unwrap_or_default();
    let q = question.clone();
    let win = window.clone();
    let rid_progress = rid.clone();
    let win_progress = window.clone();
    let reply = tauri::async_runtime::spawn_blocking(move || {
        llm::ask_with_llm_progress(
            &state,
            &q,
            0,
            |stage| {
                let _ = win_progress.emit(
                    "llm-progress",
                    serde_json::json!({ "requestId": rid_progress, "stage": stage }),
                );
            },
            |piece| {
                let _ = win.emit(
                    "llm-token",
                    serde_json::json!({ "requestId": rid, "delta": piece }),
                );
            },
        )
    })
    .await
    .map_err(|e| e.to_string())?;
    let storage = storage_for(&app);
    storage.save(&reply.state).map_err(|e| e.to_string())?;
    let derived = evaluate(&reply.state);
    Ok(AskResponse {
        state: reply.state,
        answer: reply.answer,
        intent: reply.intent,
        tool: reply.tool,
        task_added: reply.task_added,
        derived,
        classification: reply.classification,
        entities: reply.entities,
        clarification: reply.clarification,
        source: reply.source,
    })
}

#[tauri::command]
fn llm_cancel() {
    llm::cancel();
}

#[tauri::command]
fn llm_status() -> serde_json::Value {
    serde_json::json!({
        "available": llm::availability(),
        "loaded": llm::is_loaded(),
        "model_dir": llm::model_dir_display(),
    })
}

#[tauri::command]
fn import_state(app: tauri::AppHandle, json: String) -> Result<Loaded, String> {
    ensure_state_unlocked()?;
    let state = Storage::import(&json).map_err(|e| e.to_string())?;
    let storage = storage_for(&app);
    storage.save(&state).map_err(|e| e.to_string())?;
    Ok(loaded(state))
}

#[tauri::command]
fn reset_demo(app: tauri::AppHandle) -> Result<Loaded, String> {
    ensure_state_unlocked()?;
    let state = State::demo();
    let storage = storage_for(&app);
    storage.save(&state).map_err(|e| e.to_string())?;
    Ok(loaded(state))
}

#[tauri::command]
fn app_info(app: tauri::AppHandle) -> AppInfo {
    AppInfo {
        name: "Fiduce Agro".into(),
        version: env!("CARGO_PKG_VERSION").into(),
        model_samples: model_samples(),
        model_version: model_version(),
        storage_path: storage_path(&app).to_string_lossy().to_string(),
        runtime: if cfg!(target_os = "linux") {
            "Tauri 2 / WebKitGTK / Rust core"
        } else if cfg!(target_os = "android") {
            "Tauri 2 / Android WebView / Rust core"
        } else if cfg!(target_os = "windows") {
            "Tauri 2 / WebView2 / Rust core"
        } else {
            "Tauri 2 / Rust core"
        }.into(),
        llm_available: llm::availability(),
        llm_loaded: llm::is_loaded(),
        llm_model_dir: llm::model_dir_display(),
    }
}

/// Создаёт главное окно из конфигурации. В debug-сборке при заданной
/// переменной FIDUCE_AGRO_CDP_PORT открывает порт DevTools для E2E-проверок.
fn build_main_window(app: &tauri::App) -> tauri::Result<tauri::WebviewWindow> {
    let config = app
        .config()
        .app
        .windows
        .first()
        .cloned()
        .expect("в tauri.conf.json нет окна main");
    let builder = tauri::WebviewWindowBuilder::from_config(app.handle(), &config)?;
    #[cfg(all(debug_assertions, windows))]
    let builder = match std::env::var("FIDUCE_AGRO_CDP_PORT") {
        Ok(port) if !port.trim().is_empty() => {
            let args = format!(
                "--disable-features=msWebOOUI,msPdfOOUI,msSmartScreenProtection \
                 --autoplay-policy=no-user-gesture-required \
                 --remote-debugging-port={}",
                port.trim()
            );
            builder.additional_browser_args(&args)
        }
        _ => builder,
    };
    let window = builder.build()?;
    #[cfg(target_os = "windows")]
    let _ = window.set_theme(Some(tauri::Theme::Light));
    Ok(window)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .setup(|app| {
            // Модельный пакет ищется рядом с данными приложения и рядом с EXE.
            if let Ok(dir) = app.path().app_data_dir() {
                llm::register_model_dir(dir.join("llm"));
                llm::register_model_dir(dir.join("models"));
            }
            if let Ok(dir) = app.path().app_config_dir() {
                llm::register_model_dir(dir.join("llm"));
            }
            build_main_window(app)?;
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            load_state,
            evaluate_state,
            commit_state,
            ask_advisor,
            ask_advisor_llm,
            llm_cancel,
            llm_status,
            import_state,
            reset_demo,
            app_info
        ])
        .run(tauri::generate_context!())
        .expect("Fiduce Agro: не удалось запустить приложение");
}
