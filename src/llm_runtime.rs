//! Аудированная граница Rust ↔ C++ llama.cpp (FFI + загрузка библиотеки).
//! Единственный модуль ядра, где допустимы `unsafe`-блоки: они изолированы
//! здесь и проверяются security QA. Вся бизнес-логика в `core::llm`.
//!
//! Rust отвечает за типизированные инструменты, контекст, историю диалога и
//! маршрутизацию. Тяжёлые вычисления выполняет C++-библиотека llama.cpp,
//! загружаемая лениво из отдельного модельного пакета (не из EXE/APK).
//! Детерминированный советник остаётся мгновенным режимом и fallback.

use crate::core::advisor::{self, AdvisorReply};
use crate::core::analytics::{open_tasks, risks, RiskItem};
use crate::core::economics::{farm_economics, field_economics};
use crate::core::engine::{limitations_text, BASE, SCENARIOS};
use crate::core::model::State;
use crate::core::yield_model::{calc_field, coefficient, missing_factors, FACTORS};
use serde::Serialize;
use std::collections::BTreeMap;
use std::ffi::{c_char, c_int, c_void, CStr, CString};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;

static ENGINE: Mutex<Option<Engine>> = Mutex::new(None);
static CANCEL: AtomicBool = AtomicBool::new(false);
static EXTRA_DIRS: Mutex<Vec<PathBuf>> = Mutex::new(Vec::new());

type OpenFn = unsafe extern "C" fn(*const c_char, *const c_char, *const FiduceLlmConfig, *mut c_char, c_int) -> *mut c_void;
type CloseFn = unsafe extern "C" fn(*mut c_void);
type GenerateFn = unsafe extern "C" fn(
    *mut c_void,
    *const c_char,
    c_int,
    f32,
    c_int,
    f32,
    c_int,
    *const c_char,
    TokenCb,
    Option<CancelCb>,
    *mut c_void,
    *mut c_void,
) -> c_int;
type TokenCb = extern "C" fn(*const c_char, c_int, *mut c_void) -> c_int;
type CancelCb = extern "C" fn(*mut c_void) -> c_int;

#[repr(C)]
struct FiduceLlmConfig {
    n_ctx: c_int,
    n_gpu_layers: c_int,
    n_threads: c_int,
    n_batch: c_int,
}

struct Api {
    open: OpenFn,
    close: CloseFn,
    generate: GenerateFn,
}

struct Library {
    handle: sys::Lib,
    api: Api,
}

impl Drop for Library {
    fn drop(&mut self) {
        sys::unload(self.handle);
    }
}

struct Engine {
    lib: Library,
    handle: *mut c_void,
}

unsafe impl Send for Engine {}

impl Drop for Engine {
    fn drop(&mut self) {
        unsafe { (self.lib.api.close)(self.handle) };
    }
}

#[cfg(windows)]
mod sys {
    use std::ffi::{c_void, OsStr};
    use std::os::windows::ffi::OsStrExt;
    use std::path::{Path, PathBuf};

    pub type Lib = *mut c_void;

    #[link(name = "kernel32")]
    extern "system" {
        fn LoadLibraryW(name: *const u16) -> *mut c_void;
        fn GetProcAddress(handle: *mut c_void, name: *const i8) -> *mut c_void;
        fn FreeLibrary(handle: *mut c_void) -> i32;
        fn SetDllDirectoryW(path: *const u16) -> i32;
        fn GetModuleFileNameW(module: *mut c_void, buf: *mut u16, size: u32) -> u32;
    }

    fn wide(s: &OsStr) -> Vec<u16> {
        s.encode_wide().chain(std::iter::once(0)).collect()
    }

    pub fn exe_dir() -> Option<PathBuf> {
        let mut buf = vec![0u16; 1024];
        let n = unsafe { GetModuleFileNameW(std::ptr::null_mut(), buf.as_mut_ptr(), buf.len() as u32) } as usize;
        if n == 0 || n >= buf.len() {
            return None;
        }
        let s = String::from_utf16_lossy(&buf[..n]);
        Path::new(&s).parent().map(|p| p.to_path_buf())
    }

    pub fn load(path: &Path) -> Result<Lib, String> {
        if let Some(parent) = path.parent() {
            let dll_dir = wide(parent.as_os_str());
            unsafe { SetDllDirectoryW(dll_dir.as_ptr()) };
        }
        let w = wide(path.as_os_str());
        let h = unsafe { LoadLibraryW(w.as_ptr()) };
        if h.is_null() {
            Err(format!("не удалось загрузить {}", path.display()))
        } else {
            Ok(h)
        }
    }

    pub fn sym(lib: Lib, name: &str) -> Result<*mut c_void, String> {
        let c = std::ffi::CString::new(name).map_err(|_| "bad symbol".to_string())?;
        let p = unsafe { GetProcAddress(lib, c.as_ptr()) };
        if p.is_null() { Err(format!("символ {} не найден", name)) } else { Ok(p) }
    }

    pub fn unload(lib: Lib) {
        unsafe { FreeLibrary(lib) };
    }

    pub fn native_lib_dir() -> Option<PathBuf> {
        None
    }
}

#[cfg(unix)]
mod sys {
    use std::ffi::{c_char, c_void, CString};
    use std::path::{Path, PathBuf};

    pub type Lib = *mut c_void;

    #[cfg(any(target_os = "android", target_os = "linux"))]
    #[link(name = "dl")]
    extern "C" {
        fn dlopen(filename: *const c_char, flag: i32) -> *mut c_void;
        fn dlsym(handle: *mut c_void, symbol: *const c_char) -> *mut c_void;
        fn dlclose(handle: *mut c_void) -> i32;
    }

    #[cfg(not(any(target_os = "android", target_os = "linux")))]
    extern "C" {
        fn dlopen(filename: *const c_char, flag: i32) -> *mut c_void;
        fn dlsym(handle: *mut c_void, symbol: *const c_char) -> *mut c_void;
        fn dlclose(handle: *mut c_void) -> i32;
    }

    pub fn exe_dir() -> Option<PathBuf> {
        std::env::current_exe().ok().and_then(|p| p.parent().map(|x| x.to_path_buf()))
    }

    pub fn load(path: &Path) -> Result<Lib, String> {
        let c = CString::new(path.to_string_lossy().as_bytes()).map_err(|_| "bad path".to_string())?;
        let h = unsafe { dlopen(c.as_ptr(), 2) };
        if h.is_null() {
            Err(format!("не удалось загрузить {}", path.display()))
        } else {
            Ok(h)
        }
    }

    pub fn sym(lib: Lib, name: &str) -> Result<*mut c_void, String> {
        let c = CString::new(name).map_err(|_| "bad symbol".to_string())?;
        let p = unsafe { dlsym(lib, c.as_ptr()) };
        if p.is_null() { Err(format!("символ {} не найден", name)) } else { Ok(p) }
    }

    pub fn unload(lib: Lib) {
        unsafe { dlclose(lib) };
    }

    /// Каталог нативных библиотек APK (nativeLibraryDir), где лежат
    /// libfiduce_llm.so / libllama.so / libggml*.so.
    pub fn native_lib_dir() -> Option<PathBuf> {
        let maps = std::fs::read_to_string("/proc/self/maps").ok()?;
        for line in maps.lines() {
            if let Some(pos) = line.find('/') {
                let path = line[pos..].trim();
                if path.ends_with(".so") {
                    if let Some(parent) = Path::new(path).parent() {
                        let s = parent.to_string_lossy();
                        if s.contains("/lib/") || s.ends_with("/lib64") {
                            return Some(parent.to_path_buf());
                        }
                    }
                }
            }
        }
        None
    }
}

fn lib_filename() -> &'static str {
    if cfg!(windows) { "fiduce_llm.dll" } else { "libfiduce_llm.so" }
}

/// Зарегистрировать каталог модельного пакета (используется оболочками).
pub fn register_model_dir(path: impl Into<PathBuf>) {
    let p = path.into();
    if let Ok(mut dirs) = EXTRA_DIRS.lock() {
        if !dirs.contains(&p) {
            dirs.push(p);
        }
    }
}

fn candidate_dirs() -> Vec<PathBuf> {
    let mut dirs: Vec<PathBuf> = Vec::new();
    let mut push = |p: PathBuf| {
        if !p.as_os_str().is_empty() && !dirs.contains(&p) {
            dirs.push(p);
        }
    };
    if let Some(v) = std::env::var_os("FIDUCE_LLM_DIR") {
        push(PathBuf::from(v));
    }
    if let Ok(extra) = EXTRA_DIRS.lock() {
        for p in extra.iter() {
            push(p.clone());
        }
    }
    if let Some(libdir) = sys::native_lib_dir() {
        push(libdir);
    }
    if let Some(exe) = sys::exe_dir() {
        push(exe.join("llm"));
        push(exe.join("models"));
        push(exe.join("fiduce-llm"));
    }
    if let Ok(cwd) = std::env::current_dir() {
        push(cwd.join("llm"));
        push(cwd.join("models"));
    }
    if cfg!(target_os = "android") {
        push(PathBuf::from("/sdcard/Android/data/ru.rgau.fiduceagro/files/llm"));
        push(PathBuf::from("/storage/emulated/0/Android/data/ru.rgau.fiduceagro/files/llm"));
        push(PathBuf::from("/data/local/tmp/fiduce-llm"));
        push(PathBuf::from("/data/user/0/ru.rgau.fiduceagro/files/llm"));
    }
    dirs
}

fn find_model_in(dir: &Path) -> Option<PathBuf> {
    if let Some(v) = std::env::var_os("FIDUCE_LLM_MODEL") {
        let p = PathBuf::from(v);
        if p.is_file() {
            return Some(p);
        }
    }
    let preferred = dir.join("model.gguf");
    if preferred.is_file() {
        return Some(preferred);
    }
    let mut found: Vec<PathBuf> = std::fs::read_dir(dir)
        .ok()?
        .filter_map(|e| e.ok().map(|x| x.path()))
        .filter(|p| p.is_file() && p.extension().and_then(|x| x.to_str()).map(|x| x.eq_ignore_ascii_case("gguf")).unwrap_or(false))
        .collect();
    found.sort();
    found.into_iter().next()
}

/// Найти библиотеку llama.cpp и файл модели в модельном пакете.
/// На Windows библиотека и веса обычно лежат рядом; на Android нативные .so
/// находятся в каталоге библиотек APK, а веса — во внешнем модельном пакете.
pub fn locate() -> Option<(PathBuf, PathBuf, PathBuf)> {
    let dirs = candidate_dirs();
    let lib_name = lib_filename();
    for dir in &dirs {
        let lib_path = dir.join(lib_name);
        if lib_path.is_file() {
            if let Some(model) = find_model_in(dir) {
                return Some((lib_path, model, dir.clone()));
            }
        }
    }
    let lib_path = dirs.iter().map(|d| d.join(lib_name)).find(|p| p.is_file())?;
    for dir in &dirs {
        if let Some(model) = find_model_in(dir) {
            return Some((lib_path, model, dir.clone()));
        }
    }
    None
}

/// Доступна ли локальная LLM (без загрузки модели в память).
pub fn availability() -> bool {
    locate().is_some()
}

fn env_int(name: &str, default: i32) -> i32 {
    std::env::var(name).ok().and_then(|v| v.parse::<i32>().ok()).unwrap_or(default)
}

fn load_engine() -> Result<(), String> {
    let mut guard = ENGINE.lock().map_err(|_| "llm lock".to_string())?;
    if guard.is_some() {
        return Ok(());
    }
    let (lib_path, model_path, _dir) = locate().ok_or_else(|| "модельный пакет LLM не найден".to_string())?;
    let handle = sys::load(&lib_path)?;
    let open = unsafe { std::mem::transmute::<*mut c_void, OpenFn>(sys::sym(handle, "fiduce_llm_open")?) };
    let close = unsafe { std::mem::transmute::<*mut c_void, CloseFn>(sys::sym(handle, "fiduce_llm_close")?) };
    let generate = unsafe { std::mem::transmute::<*mut c_void, GenerateFn>(sys::sym(handle, "fiduce_llm_generate")?) };
    let lib = Library { handle, api: Api { open, close, generate } };
    let default_ctx = if cfg!(target_os = "android") { 4096 } else { 8192 };
    let default_gpu = if cfg!(target_os = "android") { 0 } else { 99 };
    let threads = std::thread::available_parallelism().map(|n| n.get() as i32 - 1).unwrap_or(4).clamp(1, 8);
    let cfg = FiduceLlmConfig {
        n_ctx: env_int("FIDUCE_LLM_CTX", default_ctx),
        n_gpu_layers: env_int("FIDUCE_LLM_GPU_LAYERS", default_gpu),
        n_threads: env_int("FIDUCE_LLM_THREADS", threads),
        n_batch: env_int("FIDUCE_LLM_BATCH", 256),
    };
    let c_model = CString::new(model_path.to_string_lossy().as_bytes()).map_err(|_| "bad model path".to_string())?;
    let lib_dir = lib_path.parent().map(|p| p.to_string_lossy().into_owned()).unwrap_or_default();
    let c_libdir = CString::new(lib_dir).map_err(|_| "bad lib path".to_string())?;
    let mut err = [0 as c_char; 512];
    let handle = unsafe { (lib.api.open)(c_model.as_ptr(), c_libdir.as_ptr(), &cfg, err.as_mut_ptr(), err.len() as c_int) };
    if handle.is_null() {
        let msg = unsafe { CStr::from_ptr(err.as_ptr()) }.to_string_lossy().into_owned();
        return Err(if msg.is_empty() { "не удалось загрузить модель".into() } else { msg });
    }
    *guard = Some(Engine { lib, handle });
    Ok(())
}

/// Ленивая загрузка модели (публичная для прогрева/проверок).
pub fn ensure_loaded() -> Result<(), String> {
    load_engine()
}

/// Освободить память, занятую моделью и контекстом.
pub fn unload() {
    if let Ok(mut guard) = ENGINE.lock() {
        let _ = guard.take();
    }
}

pub fn is_loaded() -> bool {
    ENGINE.lock().map(|g| g.is_some()).unwrap_or(false)
}

/// Отменить текущую генерацию (потокобезопасно).
pub fn cancel() {
    CANCEL.store(true, Ordering::SeqCst);
}

struct StreamCtx<'a> {
    bytes: Vec<u8>,
    emitted: usize,
    on_token: &'a mut dyn FnMut(&str),
}

extern "C" fn token_cb(piece: *const c_char, len: c_int, user: *mut c_void) -> c_int {
    if piece.is_null() || len <= 0 || user.is_null() {
        return 0;
    }
    let ctx = unsafe { &mut *(user as *mut StreamCtx) };
    let data = unsafe { std::slice::from_raw_parts(piece as *const u8, len as usize) };
    ctx.bytes.extend_from_slice(data);
    let pending = &ctx.bytes[ctx.emitted..];
    match std::str::from_utf8(pending) {
        Ok(s) => {
            if !s.is_empty() {
                (ctx.on_token)(s);
                ctx.emitted += s.len();
            }
        }
        Err(e) => {
            let n = e.valid_up_to();
            if n > 0 {
                let s = unsafe { std::str::from_utf8_unchecked(&pending[..n]) };
                (ctx.on_token)(s);
                ctx.emitted += n;
            }
        }
    }
    0
}

extern "C" fn cancel_cb(user: *mut c_void) -> c_int {
    if user.is_null() {
        return 0;
    }
    let flag = unsafe { &*(user as *const AtomicBool) };
    if flag.load(Ordering::Relaxed) { 1 } else { 0 }
}

struct Generation {
    text: String,
    cancelled: bool,
}

fn generate(prompt: &str, max_tokens: usize, on_token: &mut dyn FnMut(&str)) -> Result<Generation, String> {
    load_engine()?;
    let mut guard = ENGINE.lock().map_err(|_| "llm lock".to_string())?;
    let engine = guard.as_mut().ok_or_else(|| "LLM не загружена".to_string())?;
    CANCEL.store(false, Ordering::SeqCst);
    let c_prompt = CString::new(prompt).map_err(|_| "prompt contains NUL".to_string())?;
    let stop = CString::new("<|im_end|>").unwrap();
    let mut ctx = StreamCtx { bytes: Vec::new(), emitted: 0, on_token };
    let cancel_ptr = &CANCEL as *const AtomicBool as *mut c_void;
    let rc = unsafe {
        (engine.lib.api.generate)(
            engine.handle,
            c_prompt.as_ptr(),
            max_tokens as c_int,
            0.35,
            40,
            0.9,
            42,
            stop.as_ptr(),
            token_cb,
            Some(cancel_cb),
            cancel_ptr,
            &mut ctx as *mut StreamCtx as *mut c_void,
        )
    };
    let text = String::from_utf8_lossy(&ctx.bytes).trim().to_string();
    match rc {
        0 => Ok(Generation { text, cancelled: false }),
        1 => Ok(Generation { text, cancelled: true }),
        code => Err(format!("llama.cpp вернул код {}", code)),
    }
}

#[derive(Serialize)]
struct ToolField {
    id: u64,
    name: String,
    crop: String,
    area_ha: f64,
    base_yield_t_ha: f64,
    factors: BTreeMap<String, Option<f64>>,
    yield_t_ha: f64,
    volume_t: f64,
    revenue_rub: f64,
    cost_rub: f64,
    profit_rub: f64,
    profitability_percent: f64,
    missing_factors: Vec<String>,
}

#[derive(Serialize)]
struct ToolScenario {
    name: String,
    multiplier: f64,
    volume_t: f64,
    revenue_rub: f64,
    cost_rub: f64,
    profit_rub: f64,
    profitability_percent: f64,
}

#[derive(Serialize)]
struct ToolTask {
    id: u64,
    text: String,
    done: bool,
    field_id: Option<u64>,
    due: Option<String>,
    priority: Option<String>,
}

/// Строго типизированный снимок всех модулей приложения для LLM.
#[derive(Serialize)]
struct FarmTools {
    farm: String,
    region: String,
    season: i64,
    total_area_ha: f64,
    total_volume_t: f64,
    average_yield_t_ha: f64,
    revenue_rub: f64,
    cost_rub: f64,
    profit_rub: f64,
    profitability_percent: f64,
    scenarios: Vec<ToolScenario>,
    fields: Vec<ToolField>,
    risks: Vec<RiskItem>,
    tasks: Vec<ToolTask>,
    assumptions: String,
}

fn tools_snapshot(state: &State) -> FarmTools {
    let econ = farm_economics(&state.fields, BASE);
    let fields = state
        .fields
        .iter()
        .map(|f| {
            let y = calc_field(f, BASE);
            let ec = field_economics(f, BASE);
            let mut factors = BTreeMap::new();
            for key in FACTORS {
                factors.insert(key.to_string(), coefficient(f, key));
            }
            ToolField {
                id: f.id,
                name: f.name.clone(),
                crop: f.crop.clone(),
                area_ha: f.area,
                base_yield_t_ha: f.base,
                factors,
                yield_t_ha: y.y,
                volume_t: y.t,
                revenue_rub: ec.revenue,
                cost_rub: ec.cost,
                profit_rub: ec.profit,
                profitability_percent: ec.profitability,
                missing_factors: missing_factors(f).into_iter().map(|s| s.to_string()).collect(),
            }
        })
        .collect();
    let scenarios = SCENARIOS
        .iter()
        .map(|(key, k, name)| {
            let e = farm_economics(&state.fields, *k);
            ToolScenario {
                name: format!("{} ({})", name, key),
                multiplier: *k,
                volume_t: e.t,
                revenue_rub: e.r,
                cost_rub: e.c,
                profit_rub: e.p,
                profitability_percent: e.profitability,
            }
        })
        .collect();
    let tasks = open_tasks(state)
        .into_iter()
        .map(|t| ToolTask {
            id: t.id,
            text: t.text.clone(),
            done: t.done,
            field_id: t.field_id,
            due: t.due.clone(),
            priority: t.priority.clone(),
        })
        .collect();
    FarmTools {
        farm: state.name.clone(),
        region: state.region.clone(),
        season: state.season,
        total_area_ha: econ.a,
        total_volume_t: econ.t,
        average_yield_t_ha: econ.y,
        revenue_rub: econ.r,
        cost_rub: econ.c,
        profit_rub: econ.p,
        profitability_percent: econ.profitability,
        scenarios,
        fields,
        risks: risks(state),
        tasks,
        assumptions: limitations_text(state),
    }
}

fn num(v: f64) -> String {
    if (v - v.round()).abs() < 1e-9 {
        format!("{:.0}", v)
    } else {
        let s = format!("{:.2}", v);
        s.trim_end_matches('0').trim_end_matches('.').to_string()
    }
}

fn fact_text(tools: &FarmTools) -> String {
    let mut s = String::new();
    s.push_str(&format!(
        "Хозяйство: {}; регион: {}; сезон: {}.\n",
        tools.farm, tools.region, tools.season
    ));
    s.push_str(&format!(
        "Итого по хозяйству: площадь {} га; сбор {} т; средняя урожайность {} т/га; выручка {} ₽; затраты {} ₽; прибыль {} ₽; рентабельность к затратам {}%.\n",
        num(tools.total_area_ha), num(tools.total_volume_t), num(tools.average_yield_t_ha),
        num(tools.revenue_rub), num(tools.cost_rub), num(tools.profit_rub), num(tools.profitability_percent)
    ));
    s.push_str("Поля (база, коэффициенты, урожайность, сбор, выручка, затраты, прибыль, рентабельность):\n");
    for f in &tools.fields {
        let fac = f.factors.iter().map(|(k, v)| format!("{}={}", crate::core::yield_model::factor_label(k), v.map(num).unwrap_or_else(|| "нет данных (1)".into()))).collect::<Vec<_>>().join(", ");
        s.push_str(&format!(
            "- {} ({}): {} га; база {} т/га; {}; урожайность {} т/га; сбор {} т; выручка {} ₽; затраты {} ₽; прибыль {} ₽; рентабельность {}%.",
            f.name, f.crop, num(f.area_ha), num(f.base_yield_t_ha), fac, num(f.yield_t_ha),
            num(f.volume_t), num(f.revenue_rub), num(f.cost_rub), num(f.profit_rub), num(f.profitability_percent)
        ));
        if !f.missing_factors.is_empty() {
            s.push_str(&format!(" Нет данных по факторам: {}.", f.missing_factors.join(", ")));
        }
        s.push('\n');
    }
    s.push_str("Пять погодных сценариев (коэффициент):\n");
    for sc in &tools.scenarios {
        s.push_str(&format!(
            "- {}: сбор {} т; выручка {} ₽; затраты {} ₽; прибыль {} ₽; рентабельность {}%.\n",
            sc.name, num(sc.volume_t), num(sc.revenue_rub), num(sc.cost_rub), num(sc.profit_rub), num(sc.profitability_percent)
        ));
    }
    if tools.risks.is_empty() {
        s.push_str("Риски: явных рисков не найдено.\n");
    } else {
        s.push_str("Риски:\n");
        for r in &tools.risks {
            s.push_str(&format!("- {} (важность: {})\n", r.message, r.severity));
        }
    }
    if tools.tasks.is_empty() {
        s.push_str("Открытые задачи: нет.\n");
    } else {
        s.push_str("Открытые задачи:\n");
        for task in &tools.tasks {
            s.push_str(&format!("- №{}: {}", task.id, task.text));
            if let Some(d) = &task.due { s.push_str(&format!("; срок {}", d)); }
            if let Some(p) = &task.priority { s.push_str(&format!("; приоритет {}", p)); }
            s.push('\n');
        }
    }
    s.push_str(&format!("Допущения и ограничения: {}", tools.assumptions));
    s
}

fn lower_question(question: &str) -> String {
    question.trim().to_lowercase().replace('ё', "е")
}

fn contains_any_text(lower: &str, words: &[&str]) -> bool {
    words.iter().any(|w| lower.contains(w))
}

/// Явный агроконтекст: поле, культура, хозяйство, урожай, экономика или погода.
/// Нужен, чтобы случайное совпадение ML-класса не перехватывало общий вопрос.
fn has_agri_context(state: &State, lower: &str) -> bool {
    if crate::core::advisor::find_field(state, lower).is_some() {
        return true;
    }
    contains_any_text(
        lower,
        &[
            "пол", "урожа", "урожай", "сбор", "валов", "намолот", "почв", "грунт", "погод",
            "засух", "дожд", "посев", "посад", "растен", "культур", "пшениц", "подсолнеч",
            "ячмен", "кукуруз", "хозяйств", "агро", "удобрен", "урожайност", "прибыл",
            "выручк", "затрат", "издержк", "рентабель", "окуп", "экономик", "риск",
        ],
    )
}

fn farm_intent_has_cue(intent: &str, lower: &str) -> bool {
    match intent {
        "money" => contains_any_text(
            lower,
            &[
                "прибыл", "выручк", "затрат", "издержк", "рентабель", "окуп", "доход",
                "расход", "финанс", "себестоимост", "маржа", "экономик", "деньг",
            ],
        ),
        "yield" => contains_any_text(
            lower,
            &["урожа", "урожай", "сбор", "валов", "намолот", "урожайност", "зерн"],
        ),
        "risks" => contains_any_text(
            lower,
            &["риск", "ограничен", "проблем", "слаб", "что проверить", "фактор риска"],
        ),
        "compare" => contains_any_text(
            lower,
            &["сравн", "разниц", "какое поле", "поля", "полям", "полей"],
        ),
        "explain" => contains_any_text(lower, &["урожа", "урожай", "сбор", "пол", "почему"]),
        "fields" => contains_any_text(lower, &["пол", "хозяйств"]),
        _ => false,
    }
}

/// Результат Rust-инструмента, который нужно передать Qwen как точный контекст.
/// Общие вопросы, рекомендации и арифметика сюда не попадают, даже если старый
/// ML-классификатор ошибочно поставил им агрономический intent.
fn core_result<'a>(state: &State, question: &str, base: &'a AdvisorReply) -> Option<&'a str> {
    let lower = lower_question(question);
    let tool = base.tool.as_str();
    if matches!(
        tool,
        "yield.simulate_area"
            | "yield.simulate_weather"
            | "yield.breakdown"
            | "economics.field"
            | "yield.field"
            | "fields.summary"
    ) {
        return Some(base.answer.as_str());
    }
    if matches!(tool, "analytics.risks" | "analytics.compare") && has_agri_context(state, &lower) {
        return Some(base.answer.as_str());
    }
    if tool.starts_with("knowledge.") {
        return None;
    }
    if tool == "multi" {
        return Some(base.answer.as_str());
    }
    if tool.starts_with("advisor.")
        && has_agri_context(state, &lower)
        && farm_intent_has_cue(&base.intent, &lower)
    {
        return Some(base.answer.as_str());
    }
    None
}

/// Числовая проверка ответа LLM нужна только для фактов хозяйства/расчётов,
/// а не для общих знаний и арифметики в свободном диалоге.
fn needs_numeric_grounding(state: &State, question: &str, base: &AdvisorReply) -> bool {
    if core_result(state, question, base).is_some() {
        return true;
    }
    let lower = lower_question(question);
    crate::core::advisor::find_field(state, &lower).is_some()
}

/// Операции изменения состояния и явные команды задач остаются полностью
/// детерминированными в Rust и не отдаются генеративной модели.
fn must_return_core(base: &AdvisorReply, question: &str) -> bool {
    if base.task_added {
        return true;
    }
    match base.tool.as_str() {
        "tasks.add" | "tasks.delete" | "tasks.toggle" | "tasks.list" => true,
        "tasks.clarify" => {
            let lower = lower_question(question);
            contains_any_text(
                &lower,
                &[
                    "задач", "напомин", "список дел", "сделай", "добавь", "запиши", "удали",
                    "отметь", "выполни", "заверши", "верни",
                ],
            )
        }
        _ => false,
    }
}

fn build_prompt(
    state: &State,
    question: &str,
    core_answer: Option<&str>,
    field_idx: Option<usize>,
) -> String {
    let tools = tools_snapshot(state);
    let facts = fact_text(&tools);
    let field_hint = match field_idx.and_then(|i| tools.fields.get(i)) {
        Some(f) => format!(
            "Вопрос относится к полю «{}» ({}): площадь {} га; урожайность {} т/га; сбор {} т; выручка {} ₽; затраты {} ₽; прибыль {} ₽; рентабельность {}%. Используй эти подписанные значения строго по названиям, не переставляй выручку, затраты и прибыль.\n",
            f.name,
            f.crop,
            num(f.area_ha),
            num(f.yield_t_ha),
            num(f.volume_t),
            num(f.revenue_rub),
            num(f.cost_rub),
            num(f.profit_rub),
            num(f.profitability_percent)
        ),
        None => String::new(),
    };
    let core_block = match core_answer {
        Some(a) => format!(
            "РЕЗУЛЬТАТ ИНСТРУМЕНТА ЯДРА НА ТЕКУЩИЙ ВОПРОС (числа, единицы и действия обязательны): {}",
            a
        ),
        None => "РЕЗУЛЬТАТ ИНСТРУМЕНТА ЯДРА: для этого вопроса числовой инструмент не требуется; ответь по существу.".to_string(),
    };
    let system = format!(
        "Ты — Fiduce Intelligence, основной универсальный локальный генеративный помощник. \
Отвечай по-русски, понятно и по делу. Пиши только на русском языке, без английских и китайских слов и без Markdown-разметки. Ты ведёшь приветствия, обычный разговор, отвечаешь на общие вопросы, даёшь общие знания и рекомендации, объясняешь и выполняешь арифметику, а также помогаешь по хозяйству. \
Все числа о хозяйстве, их смысл, единицы измерения, урожайность, прибыль, риски, задачи и факты о хозяйстве бери ТОЛЬКО из блока ФАКТЫ ЯДРА, РЕЗУЛЬТАТА ИНСТРУМЕНТА и истории диалога. Не пересчитывай, не округляй, не меняй единицы и не приписывай число к другому показателю; не придумывай источники и научные показатели. Если данных о хозяйстве не хватает — прямо скажи, что нужно уточнить. \
Если вопрос не о хозяйстве (приветствие, разговор, общие знания, рекомендации, арифметика), отвечай сам, используя свои знания; не подменяй его данными хозяйства и не ограничивай такие ответы фактами хозяйства. \
Не упоминай внутренние классификаторы, модели, обучение, токены, температуру, вероятность, уверенность и метрики inference. Не используй Markdown-таблицы и жирный шрифт; короткие списки допустимы. Обычно отвечай 2–6 предложениями и предлагай практичное действие. \
Если вопрос про урожайность, прибыль, риски, погоду, почву, сценарии или задачи — опирайся на РЕЗУЛЬТАТ ИНСТРУМЕНТА ЯДРА и ФАКТЫ ЯДРА, не меняй его числа и выводы. Если это свободный вопрос или продолжение диалога — ответь естественно, используя историю и данные хозяйства.\n\
{}\nФАКТЫ ЯДРА:\n{}\n{}",
        field_hint, facts, core_block
    );
    let mut prompt = String::new();
    prompt.push_str("<|im_start|>system\n");
    prompt.push_str(&system);
    prompt.push_str("<|im_end|>\n");
    let skip = state.chat.len().saturating_sub(6);
    for msg in state.chat.iter().skip(skip) {
        let q: String = msg.q.chars().take(600).collect();
        let a: String = msg.a.chars().take(900).collect();
        prompt.push_str("<|im_start|>user\n");
        prompt.push_str(&q);
        prompt.push_str("<|im_end|>\n<|im_start|>assistant\n");
        prompt.push_str(&a);
        prompt.push_str("<|im_end|>\n");
    }
    prompt.push_str("<|im_start|>user\n");
    prompt.push_str(question.trim());
    prompt.push_str("<|im_end|>\n<|im_start|>assistant\n");
    prompt
}

fn extract_numbers(text: &str) -> Vec<f64> {
    let chars: Vec<char> = text.replace([' ', '\u{a0}', '\u{202f}', '_'], "").chars().collect();
    let mut out = Vec::new();
    let mut i = 0usize;
    while i < chars.len() {
        if !chars[i].is_ascii_digit() { i += 1; continue; }
        let start = i;
        while i < chars.len() && chars[i].is_ascii_digit() { i += 1; }
        if i + 1 < chars.len() && (chars[i] == '.' || chars[i] == ',') && chars[i + 1].is_ascii_digit() {
            i += 1;
            while i < chars.len() && chars[i].is_ascii_digit() { i += 1; }
        }
        let raw: String = chars[start..i].iter().map(|c| if *c == ',' { '.' } else { *c }).collect();
        if let Ok(v) = raw.parse::<f64>() {
            let marker_ok = v.fract() == 0.0 && v <= 20.0 && i < chars.len() && (chars[i] == '.' || chars[i] == ')');
            if !marker_ok {
                out.push(v);
            }
        }
    }
    out
}

fn numerically_grounded(answer: &str, facts: &str, core_answer: &str, question: &str) -> bool {
    let mut allowed = extract_numbers(facts);
    allowed.extend(extract_numbers(core_answer));
    allowed.extend(extract_numbers(question));
    for n in extract_numbers(answer) {
        let ok = allowed.iter().any(|a| (a - n).abs() <= 0.0051_f64.max(1e-6 * a.abs()));
        if !ok {
            return false;
        }
    }
    true
}

/// Гибридный ответ: ядро мгновенно считает инструменты и состояние, затем
/// локальная LLM (если доступна) объясняет результат и ведёт свободный диалог.
/// При отсутствии модели или ошибке возвращается детерминированный ответ ядра.
pub fn ask_with_llm<F: FnMut(&str)>(state: &State, question: &str, now_ms: u64, on_token: F) -> AdvisorReply {
    ask_with_llm_progress(state, question, now_ms, |_: &str| {}, on_token)
}

/// То же, что `ask_with_llm`, но с живыми стадиями прогресса для интерфейса:
/// «Анализирую…» → «Считаю…» → «Формирую ответ…».
pub fn ask_with_llm_progress<P: FnMut(&str), F: FnMut(&str)>(
    state: &State,
    question: &str,
    now_ms: u64,
    mut on_progress: P,
    mut on_token: F,
) -> AdvisorReply {
    on_progress("Анализирую…");
    let mut base = advisor::ask(state, question, now_ms);
    on_progress("Считаю…");
    // Изменение задач и явные команды задач полностью контролирует Rust.
    if must_return_core(&base, question) || !availability() {
        return base;
    }
    let lower = lower_question(question);
    let field_idx = advisor::find_field(state, &lower);
    let core = core_result(state, question, &base);
    let require_grounding = needs_numeric_grounding(state, question, &base);
    let prompt = build_prompt(state, question, core, field_idx);
    let tools = tools_snapshot(state);
    let facts = fact_text(&tools);
    on_progress("Формирую ответ…");
    let result = generate(&prompt, 420, &mut on_token);
    match result {
        Ok(gen) => {
            // Для фактов хозяйства и расчётов не пропускаем изменённые числа.
            // Общие знания, разговор и арифметика не ограничиваются фактами.
            let grounded = !require_grounding
                || numerically_grounded(&gen.text, &facts, core.unwrap_or(""), question);
            if !gen.text.trim().is_empty() && (grounded || gen.cancelled) {
                base.answer = gen.text;
                base.source = Some(if gen.cancelled { "llm-cancelled".into() } else { "llm".into() });
                if let Some(last) = base.state.chat.last_mut() {
                    last.a = base.answer.clone();
                }
            }
            base
        }
        Err(_) => base,
    }
}

/// Проверка наличия LLM без влияния на пользовательский интерфейс.
pub fn model_dir_display() -> Option<String> {
    locate().and_then(|(_, _, d)| Some(d.to_string_lossy().to_string()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fallback_without_model_returns_core_answer() {
        let state = State::demo();
        // В тестовой среде без модельного пакета должен работать fallback.
        if !availability() {
            let r = ask_with_llm(&state, "Какая прибыль хозяйства?", 1_797_847_200_000, |_| {});
            assert!(r.answer.contains("₽") || r.answer.contains("прибыль"));
            assert!(r.source.is_none() || r.source.as_deref() != Some("llm"));
        }
    }

    #[test]
    fn tools_snapshot_uses_core_numbers() {
        let state = State::demo();
        let tools = tools_snapshot(&state);
        assert_eq!(tools.fields.len(), 2);
        assert!((tools.total_volume_t - 760.0).abs() < 1e-6);
        assert_eq!(tools.scenarios.len(), SCENARIOS.len());
    }

    #[test]
    fn free_dialog_and_general_knowledge_are_not_intercepted() {
        let state = State::demo();
        for q in [
            "Привет! Как твои дела?",
            "Какие растения стоит посадить?",
            "Как там дела с моим южным полем?",
            "Почему небо голубое?",
            "Сколько будет 25 × 4?",
            "Как улучшить состояние почвы?",
        ] {
            let base = advisor::ask(&state, q, 0);
            assert!(!must_return_core(&base, q), "свободный вопрос перехвачен: {q}");
            if q != "Как там дела с моим южным полем?" {
                assert!(core_result(&state, q, &base).is_none(), "лишний core-контекст: {q} -> {}", base.tool);
                assert!(!needs_numeric_grounding(&state, q, &base), "лишняя числовая проверка: {q}");
            } else {
                assert!(needs_numeric_grounding(&state, q, &base), "факты поля должны проверяться");
            }
        }
    }

    #[test]
    fn farm_calculations_use_core_results_and_grounding() {
        let state = State::demo();
        for q in [
            "Сколько прибыли хозяйства?",
            "Какая урожайность первого поля?",
            "Какой прогноз урожая?",
            "Какие риски на полях?",
        ] {
            let base = advisor::ask(&state, q, 0);
            assert!(!must_return_core(&base, q), "расчёт можно объяснить через Qwen: {q}");
            assert!(core_result(&state, q, &base).is_some(), "нет результата Rust: {q} -> {}", base.tool);
            assert!(needs_numeric_grounding(&state, q, &base), "нужна проверка чисел: {q}");
        }
        let add = advisor::ask(&state, "Запиши задачу: осмотреть южное поле завтра", 1_797_847_200_000);
        assert!(add.task_added);
        assert!(must_return_core(&add, "Запиши задачу: осмотреть южное поле завтра"));
    }
}
