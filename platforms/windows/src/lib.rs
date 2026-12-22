//! Fiduce Agro — Windows-приложение (Tauri 2 + WebView2).
//! Вся математика, ML, задачи и хранение выполняются в Rust-ядре.

use agro_calculator::core::advisor::{ask, Entity};
use agro_calculator::core::engine::{evaluate, EngineDerived};
use agro_calculator::core::ml::{model_samples, model_version, Classification};
use agro_calculator::core::model::State;
use agro_calculator::core::storage::Storage;
use serde::Serialize;
use std::path::PathBuf;
use tauri::Manager;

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
}

#[derive(Serialize)]
struct AppInfo {
    name: String,
    version: String,
    model_samples: usize,
    model_version: u32,
    storage_path: String,
    runtime: String,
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
    })
}

#[tauri::command]
fn import_state(app: tauri::AppHandle, json: String) -> Result<Loaded, String> {
    let state = Storage::import(&json).map_err(|e| e.to_string())?;
    let storage = storage_for(&app);
    storage.save(&state).map_err(|e| e.to_string())?;
    Ok(loaded(state))
}

#[tauri::command]
fn reset_demo(app: tauri::AppHandle) -> Result<Loaded, String> {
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
        runtime: "Tauri 2 / WebView2 / Rust core".into(),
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
            build_main_window(app)?;
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            load_state,
            evaluate_state,
            commit_state,
            ask_advisor,
            import_state,
            reset_demo,
            app_info
        ])
        .run(tauri::generate_context!())
        .expect("Fiduce Agro: не удалось запустить приложение");
}
