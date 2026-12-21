# Платформы Fiduce Agro

Ядро (`agro-calculator`, корень репозитория) не зависит от ОС и GUI: это чистый
Rust с `serde`/`serde_json`. Один и тот же крейт используют CLI, Windows-приложение
(Tauri 2 + WebView2) и будущая Android-сборка.

## Windows: `platforms/windows`

Нативное автономное приложение `FiduceAgro.exe`:

- окно 1440×1000 (минимум 360×640), интерфейс Fiduce Agro из `dist/desktop/index.html`;
- фронтенд встроен в бинарник на этапе сборки, сеть и Node.js не нужны;
- вся математика, ML-советник, задачи, проверки и хранение — в Rust-ядре;
- WebView2 не имеет доступа к файловой системе и сети (разрешение `core:default`).

### Структура

```
platforms/windows/
  Cargo.toml            отдельный workspace, профиль release: opt-level="z", LTO, strip
  tauri.conf.json       окно и встроенный фронтенд ../../dist/desktop
  capabilities/default.json  разрешения окна main
  src/main.rs           команды Tauri и создание окна
  icons/                icon.ico, icon.png
```

### Команды моста `window.AgroNative` (`src/ui/bridge.js`)

| Метод | Команда Rust | Что делает |
|---|---|---|
| `load()` | `load_state` | читает `state.json` (или демо-пример), возвращает `{state, derived}` |
| `commit(state)` | `commit_state` | атомарно сохраняет состояние, возвращает `{state, derived}` |
| `ask(state, q)` | `ask_advisor` | локальный советник (правила + ML), сохраняет задачи/чат |
| `importState(json)` | `import_state` | валидирует и импортирует JSON состояния |
| `reset()` | `reset_demo` | сбрасывает хранилище к учебному примеру |
| `info()` | `app_info` | имя, версия, число примеров модели, путь хранилища |

`derived` — полный производный результат `evaluate(&state)` (прогнозы по полям и
сценариям, экономика, проверки, аналитика, риски, отчёт, ограничения). Интерфейс
использует эти значения, а не дублирует формулы; в обычном браузере (без Tauri)
остаётся встроенный JS-резерв для предпросмотра и визуальных тестов.

Хранилище: `%APPDATA%\ru.rgau.fiduceagro\state.json`. Запись атомарная (временный
файл + переименование), предыдущая версия остаётся в `state.json.bak`; повреждённый
файл при старте сохраняется как `state.corrupt-<время>.json`, приложение открывает демо.

### Сборка Windows EXE

Нужны Rust (MSVC toolchain) и WebView2 Runtime (встроен в Windows 10/11).
Python нужен только для сборки фронтенда.

```powershell
python scripts\build_desktop_ui.py
cargo build --manifest-path platforms\windows\Cargo.toml --release
```

Результат: `platforms\windows\target\release\FiduceAgro.exe` (если задан
`CARGO_TARGET_DIR`, бинарник будет в `%CARGO_TARGET_DIR%\release\`).
Для изолированной сборки вне репозитория можно задать
`CARGO_TARGET_DIR=E:\KARDON_WORK\temp\opencode\agro-target`.

`scripts\build_desktop_ui.py` встраивает `field-art.jpg`, `logo.jpg`, `model.json`
и `src/ui/bridge.js` в `dist/desktop/index.html`. Файл не коммитится (генерируется).

### Нативный E2E-тест (debug)

В debug-сборке переменная `FIDUCE_AGRO_CDP_PORT` открывает порт DevTools WebView2.
В release-сборке этот код отключён (`#[cfg(debug_assertions)]`).

```powershell
python scripts\build_desktop_ui.py
$env:CARGO_TARGET_DIR = "E:\KARDON_WORK\temp\opencode\agro-target"
cargo build --manifest-path platforms\windows\Cargo.toml
$env:FIDUCE_AGRO_CDP_PORT = "9333"
Start-Process "$env:CARGO_TARGET_DIR\debug\FiduceAgro.exe"
python scripts\e2e_native.py 9333
```

Скрипт проверяет `AgroNative.info/load/commit/ask/importState/reset`, реальное
редактирование формы поля (submit → Rust → перерисовка), сохранение после
перезагрузки страницы, навигацию по разделам и отсутствие JS-ошибок. Нужен
Python-пакет `websockets`. В конце состояние сбрасывается к демо.

## Android: тот же Rust-крейт

В репозитории нет Android SDK/NDK, поэтому APK на Rust-ядре здесь не собирался.
Предусловия для следующего шага:

1. Ядро не содержит Windows/FFI-зависимостей, `cargo check --target aarch64-linux-android`
   (после `rustup target add aarch64-linux-android` и установки NDK) проверяет его без изменений.
2. Экспортировать ядро в Android можно через JNI-обёртку (`jni` crate) поверх
   `evaluate`, `ask`, `Storage::import` и `serde_json` — весь контракт состояния
   уже сериализуем. Для сборки использовать `cargo-ndk` и стандартный
   `fiduce-agro/android-standard` (WebView + assets) как UI-оболочку.
3. Интерфейс уже работает без Rust-ядра: в WebView `window.AgroNative` отсутствует,
   и `app.html` использует встроенный JS-резерв. Достаточно реализовать в Kotlin
   объект `AgroNative` с теми же шестью методами, что и `src/ui/bridge.js`.

Прототип `fiduce-agro/FiduceAgro.apk` и `android-standard` — это исходная
HTML-оболочка без Rust-ядра; она сохранена как референс дизайна и запасной вариант.
