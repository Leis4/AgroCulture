# AgroCalculator — Fiduce Agro

Офлайн-приложение для прогнозирования урожайности и агрорасчётов: вычислительное ядро на Rust, интерфейс Fiduce Agro (ПК + мобилка), локальный ML-советник, задачи и отчёты. Основной результат этапа — автономное Windows-приложение `FiduceAgro.exe` (Tauri 2 + WebView2) на том же Rust-ядре, которое готово к последующей Android-сборке.

## Структура

```
src/
  core/       Участник 1: Rust-ядро — урожайность, экономика, аналитика, 3 проверки,
              ML-советник (Naive Bayes), задачи, отчёты, валидация, атомарное хранение
  ui/         Участник 2: bridge.js — мост интерфейса Fiduce Agro к Rust-ядру
  lib.rs      публичный API ядра (evaluate, ask, State, Storage)
  main.rs     CLI agro-cli: check / evaluate / ask / bench
platforms/
  windows/    Windows-приложение Tauri 2 + WebView2 (FiduceAgro.exe)
  README.md   архитектура, сборка EXE, нативный E2E-тест, путь к Android
fiduce-agro/  рабочий прототип 0.2 и референс дизайна: app.html, изображения,
              model.json, автономный FiduceAgro.html, android-standard, FiduceAgro.apk
ml/           датасет намерений (168 примеров), обучение, отдельный holdout (34) и отчёт
scripts/      build_desktop_ui.py, visual_regression.py, e2e_native.py
tests/        контрактные тесты ядра (35 тестов)
docs/         Участник 3: материалы и эталонные скриншоты дизайна в docs/design-reference
```

## Проверка

```bash
cargo test                              # 35 тестов ядра
cargo clippy --all-targets -- -D warnings
python ml/evaluation/evaluate_advisor.py  # точность ML-советника на holdout
python scripts/visual_regression.py       # сохранение дизайна (нужен Chromium/Playwright)
```

Фактические результаты на текущей машине (21.12.2026):

- `cargo test`: 35 passed, 0 failed; `clippy -D warnings`: без предупреждений.
- ML-советник: 30 из 34 на отдельном holdout = 88,24 %; средняя задержка классификации 0,019 мс.
- Визуальная регрессия: скриншоты `desktop-1440x1000` и `mobile-390x844` пиксельно совпадают с эталоном (`docs/design-reference/baseline`), JS-ошибок и горизонтального переполнения нет.
- `agro-cli bench` (release): `evaluate` для 2 полей — 0,052 мс/вызов, ML-классификация — 0,006 мс, `ask` — 0,007 мс.
- Windows EXE (release): 2,86 МБ; нативный E2E-тест через WebView2 CDP пройден (загрузка, сохранение, советник, импорт, сброс, редактирование формы, перезагрузка без потери данных, 0 JS-ошибок).

## Запуск CLI

Нужен установленный Rust (https://rustup.rs).

```bash
cargo run --release                    # контрольная строка
cargo run --release -- check           # три обязательные проверки
cargo run --release -- evaluate        # JSON производного результата
cargo run --release -- ask "сколько прибыли у первого поля?"
cargo run --release -- bench           # микро-замеры ядра
```

## Windows-приложение Fiduce Agro

```powershell
python scripts\build_desktop_ui.py
cargo build --manifest-path platforms\windows\Cargo.toml --release
```

Результат — `platforms\windows\target\release\FiduceAgro.exe` (около 3 МБ). Установка Python, Rust, Node.js или .NET не требуется; нужен только WebView2 Runtime, встроенный в Windows 10/11. Интерфейс, шрифтовая графика, ML-модель и все ресурсы встроены в EXE, сеть не используется. Данные хранятся в `%APPDATA%\ru.rgau.fiduceagro\state.json` атомарно, с резервной копией `.bak`.

Подробности: [platforms/README.md](platforms/README.md). Нативный E2E-тест: `scripts/e2e_native.py` (инструкция в том же файле).

## Интерфейс и сохранение дизайна

- В браузере (и в мобильном прототипе) `fiduce-agro/app.html` работает на встроенном JS-резерве; в desktop-сборке `scripts/build_desktop_ui.py` подключает `src/ui/bridge.js`, и интерфейс получает готовые расчёты из Rust (`window.AgroNative`).
- Внешний вид, разметка, стили и графики не менялись: эталонные снимки и метрики лежат в `docs/design-reference/baseline`, текущие — в `current`, расхождение проверяет `scripts/visual_regression.py`.
- Формулы и интерфейс не дублируют друг друга: в native-режиме `calc()` берёт урожайность сценариев из `derived`, который вернул Rust.

## Android и мобильный прототип

- Быстрый запуск на ПК без сборки: открыть `fiduce-agro/FiduceAgro.html` или запустить `fiduce-agro/FiduceAgro.exe` (исходный HTML-загрузчик).
- Android-прототип: `fiduce-agro/FiduceAgro.apk` и стандартный проект `fiduce-agro/android-standard` (WebView + встроенный HTML, без Rust-ядра).
- Rust-ядро не зависит от ОС; порядок сборки APK на его основе (JNI-обёртка, `cargo-ndk`, реализация `AgroNative` в Kotlin) описан в [platforms/README.md](platforms/README.md).

Подробности прототипа, формулы и сборку: [`fiduce-agro/README_RU.md`](fiduce-agro/README_RU.md).

## Контрольный пример

Запуск `cargo run --release` без аргументов выводит:

```
AgroCalculator: общая точка входа
```

## Как работать

1. `git pull` перед началом работы.
2. Каждый участник меняет только свою папку (`src/core`, `src/ui`, `docs`).
3. `src/main.rs` и `platforms/` трогаем только при стыковке.
4. Коммит и `git push` после проверки.
