# Runtime Engineering (Rust, Windows, Android, GPU/ML)

Краткий срез по платформам для 0.9.0-rc.1 (overnight 22.12.2026).

## Rust

- Edition 2021, без `unsafe` в коде приложения и ядра; единственный внешний
  unsafe-вызов — `GetCurrentProcess`/`K32GetProcessMemoryInfo` в dev-примере
  `examples/mem_probe.rs` (только измерение, в продукт не входит).
- Зависимости ядра: `serde`, `serde_json`; ML-инференс и база знаний — чистый Rust.
- Ленивая инициализация ML-модели через `OnceLock`: загрузка ~0,38 МБ WS
  происходит один раз при первом классификационном запросе.
- Детерминированная математика: защита от NaN/Inf, `clamp(0, MAX_YIELD)`,
  `finite_delta`; ошибки парсинга не приводят к панике в UI (Error Boundary и
  тесты production_quality).
- Наносекундные замеры: см. `NANOSECOND_BENCHMARKS.md`.

## Windows (native)

- `dist/windows/FiduceAgro.exe` — Tauri 2 + WebView2 + Rust release-сборка
  (3 282 944 Б), путь с пробелами и кириллицей поддерживается.
- Холодный старт окна: 66,1 мс; контент WebView2 догружается < 1 с
  (`perf_native_system.json`).
- Хранение: `%APPDATA%\ru.rgau.fiduceagro\state.json`, атомарная запись
  (temp + rename), `.bak` при повторном сохранении; при коррупции — `.bak`,
  затем демо-режим (покрыто тестами).
- Нативный E2E (debug+CDP): `NATIVE_E2E_OK`, JS errors 0, IPC ask ~23 мс,
  commit ~36 мс (включая save), reset ~75 мс.
- Ограничения: EXE без Authenticode, WebView2 Runtime — внешняя зависимость
  ОС; старый установленный `state.json` совместим по схеме.

## Android (arm64-v8a)

- `dist/android/FiduceAgro.apk` — 6 259 671 Б, `versionName 0.9.0-rc.1`,
  `versionCode 9000`, minSdk 24, targetSdk 36, native-code только arm64-v8a.
- Разрешение INTERNET отсутствует; приложение полностью офлайн.
- Подпись: APK Signature Scheme v2, самоподписанный демо-ключ `CN=Fiduce Agro
  Demo` (отпечаток `d77377b0…4468d33a`); см. предупреждение о переустановке.
- Asset `index.html` синхронен с текущей UI-сборкой и содержит новые
  motion-маркеры (`mHeroReveal`, `--m-banner`, `prefers-reduced-transparency`,
  `heroCta`); `verify_android.py` PASS.
- Не выполнено: запуск на физическом устройстве/эмуляторе (нет в среде).
  Чек-лист — `docs/ANDROID_TEST_PLAN.md`; адаптивность 320–480 px проверена в
  Chromium mobile emulation (`responsive_qa.json`).

## GPU / ML

- Инференс ML на CPU: hashed logistic regression, ~15,6 мкс (Rust, 52k запросов/с),
  не требует GPU/torch в рантайме; GPU не блокируется и не используется.
- Chromium/WebView-сессии: GPU приложения в покое 0,0% (`perf_native_system.json`),
  `perf_frame.json` 84–90 fps на 90 Гц, long tasks = 0.
- Обучение/сравнение моделей выполнялось в Python (sklearn) только как dev-
  процесс; артефакт `model.json` 130,9 КБ встроен в приложение.
- Вся тяжёлая графика — CSS transform/opacity и лёгкий SVG (`chart engine`),
  без WebGL/Canvas-фреймворков и без фоновых воркеров.
