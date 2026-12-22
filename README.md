# AgroCalculator — Fiduce Agro · 0.9.0-rc.1 (release candidate)

Полностью офлайн-приложение для прогнозирования урожайности и агрорасчётов:
вычислительное ядро на Rust, интерфейс Fiduce Agro (ПК + мобильная раскладка),
локальный ML-советник, задачи, отчёты и визуализация. Продукт поставляется как
автономное Windows-приложение `FiduceAgro.exe` (Tauri 2 + WebView2) и Android APK
(ARM64) на том же Rust-ядре.

## Структура

```
src/
  core/       Rust-ядро: урожайность, экономика, аналитика, 3 обязательные проверки,
              ML-советник (hashed logistic regression v2), задачи, отчёты, валидация,
              атомарное JSON-хранилище с резервной копией и восстановлением
  ui/bridge.js  мост window.AgroNative → Tauri invoke (только desktop)
  main.rs     CLI (evaluate / ask / bench / check ...)
fiduce-agro/
  app.html    исходный HTML/CSS/JS интерфейса (мобильный + desktop)
  pack.py     сборка FiduceAgro.html и синхронизация android-standard
  model.json  обученная модель советника (130 КБ)
  FiduceAgro.html / android-standard/  обновлённый прототип без native-моста
  parameters.csv, checks.csv           параметры и проверки с источниками
  android-standard/                    исходный WebView-проект (референс)
platforms/
  windows/    Tauri 2 приложение (Windows + мобильная точка входа Tauri Android)
  windows/gen/android/  генерируемый Tauri Android-проект (в .gitignore)
dist/
  desktop/index.html   собранный HTML для Tauri
  windows/FiduceAgro.exe, android/FiduceAgro.apk  итоговые сборки
ml/
  normalization.py  единая нормализация токенов для Python/Rust/JS
  datasets/   учебная выборка 1920 фраз (8 классов)
  training/   генерация датасета и обучение
  evaluation/ holdout 120 фраз, независимая оценка 111 кейсов, паритет токенизатора, аудит
scripts/      проверки, бенчмарки, сборка Windows/Android, демо- и E2E-проверки
docs/
  ANDROID_TEST_PLAN.md  статическая проверка APK и план ручного теста на устройстве
  design-reference/   утверждённый референс и baseline (pixel-identical)
  reports/            отчёты о качестве, производительности, безопасности, ML
  CHANGELOG.md        история версий
tests/        интеграционные и контрактные тесты ядра
examples/     bench_core (бенчмарк ядра), fuzz_core (фаззинг)
```

## Возможности

- Расчёт урожайности: `Y = max(0, Y_base) × K_soil × K_weather × K_seed × K_agro × K_scenario`,
  сбор `Q = Y × S`, экономика (выручка, затраты, прибыль, рентабельность).
- Демо-хозяйство: 2 поля, 200 га, 760 т; пять сценариев 0,65 / 0,80 / 1,00 / 1,15 / 1,30.
- Три проверки ТЗ (два участка, удвоение площади, пропуск фактора) — в UI и в ядре.
- ML-советник v2: holdout 120 фраз — 97,5% (3 ошибки; 96,67% с порогом), независимая
  ручная выборка 111 разговорных/ошибочных/составных запросов — 111/111 по контракту
  ответа (сырой классификатор без правил — 88,89%). Нормализация опечаток/сокращений
  едина в Python, Rust и JS; числа и сценарии считает ядро.
- Советник Phase 3: разговорные формы («скок», «чо по деньгам», «валовку»), опечатки
  команд, падежи и культуры, составные запросы из двух действий, уточнение для
  неполных/посторонних вопросов и честный отказ от выдумки.
- Motion-движок: появление карточек, счётчики, плавное открытие/закрытие модалок,
  рисование графика, анимация строки новой задачи, раскрытие параметров, микроанимации
  кнопок, тосты `role=status`, сенсорный `touch-action`, `prefers-reduced-motion`;
  завершение анимаций без «зависших» состояний и без потери данных при смене экрана.
- UX: Undo/Redo (кнопки и Ctrl+Z/Ctrl+Y), валидация коэффициентов/площади, доступные
  модальные окна (role=dialog, автофокус, Escape, возврат фокуса), сохранение введённых
  значений формы при перерисовке, демо-режим с маршрутом и тремя проверками.
- Масштабирование: 2 / 100 / 1 000 / 10 000 полей без деградации DOM (пагинация/лимит строк).
- Надёжность: атомарная запись, `.bak`-резерв и восстановление при повреждении файла,
  лимит импорта 1 МиБ, fuzz 15 500 кейсов без падений.
- Безопасность: офлайн, CSP, минимальные capabilities, только окно `main`, нет `eval`/сетевых
  API, Android-манифест без `INTERNET`, советы `cargo audit` чистые.
- Дизайн: рендер текущей сборки пиксельно совпадает с оригинальным утверждённым
  референсом (`ade8c3a:fiduce-agro/FiduceAgro.html`) на 1440×1000 и 390×844.

## Быстрый запуск

Windows (release, Tauri):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
# результат: dist\windows\FiduceAgro.exe
```

Или вручную:

```powershell
python fiduce-agro\pack.py
python scripts\build_desktop_ui.py
cargo build --manifest-path platforms\windows\Cargo.toml --release
```

CLI ядра:

```powershell
cargo run --release -- evaluate
cargo run --release -- ask "сколько прибыли у первого поля?"
cargo run --release -- bench
```

Android (ARM64 release, подписанный APK):

```powershell
$env:FIDUCE_KEYSTORE = "E:\path\fiduce.keystore"
$env:FIDUCE_KEY_ALIAS = "fiduce"
$env:FIDUCE_KEYSTORE_PASSWORD = "..."
$env:FIDUCE_KEY_PASSWORD = "..."
powershell -ExecutionPolicy Bypass -File scripts\build_android.ps1
# результат: dist\android\FiduceAgro.apk и fiduce-agro\FiduceAgro.apk
```

Скрипт использует `E:\KARDON_WORK\tools\android` и Tauri CLI по умолчанию;
пути переопределяются переменными `ANDROID_TOOLS_DIR`, `TAURI_CLI`, `CARGO_TARGET_DIR`.
Если папка `platforms/windows/gen/android` отсутствует, сначала выполните
`tauri android init` в `platforms/windows` (нужны JDK 17, Android SDK/NDK, Rust targets
`aarch64-linux-android` и, для эмулятора, `x86_64-linux-android`).

## Проверки и отчёты

| Команда | Что проверяет | Отчёт |
|---|---|---|
| `cargo test --release` | 55 тестов: 5 модульных, 35 контрактных, 15 качества/устойчивости/советника/токенизатора | — |
| `cargo run --release --example bench_core` | скорость ядра, 2–10 000 полей | `docs/reports/perf_core.json` |
| `cargo run --release --example fuzz_core` | 15 500 фаззинг-кейсов | `docs/reports/fuzz_report.json` |
| `python scripts/scientific_validation.py` | независимый расчёт, чувствительность, источники | `docs/reports/scientific_validation.json` |
| `python ml/evaluation/evaluate_advisor.py` | независимая оценка ML v2 | `ml/evaluation/latest_report.json` |
| `python ml/evaluation/audit_model.py` | аудит утечки и чистого holdout | `ml/evaluation/data_audit.json` |
| `python ml/evaluation/compare_models.py` | сравнение 3 кандидатов | `ml/evaluation/model_comparison.json` |
| `python ml/evaluation/evaluate_independent.py` | 111 независимых запросов к советнику | `ml/evaluation/independent_report.json` |
| `python scripts/data_sufficiency.py` | аудит достаточности реальных исторических данных | `docs/reports/scientific_data_audit.json` |
| `python scripts/visual_regression.py` | пиксельная регрессия по baseline | `docs/reports/screenshots_report.json` |
| `python scripts/reference_check.py` | текущий UI ↔ оригинальный референс | `docs/reports/reference_check.json` |
| `python scripts/motion_check.py` | motion/reduced-motion/счётчики (12 экранов) | `docs/reports/motion_report.json` |
| `python scripts/capture_screens.py` | 12 страниц desktop/mobile, JS-ошибки, советник | `docs/reports/screenshots_report.json` |
| `python scripts/e2e_ui_phase3.py` | демо-режим, undo/redo, валидация, модалки, touch, паритет токенизатора | `docs/reports/ui_e2e.json` |
| `python scripts/perf_frame.py` | 90 Гц: FPS, p50/p95/p99, пропущенные кадры, input→frame | `docs/reports/perf_frame.json` |
| `python scripts/perf_native_system.py` | холодный/повторный запуск EXE, RSS, CPU, GPU | `docs/reports/perf_native_system.json` |
| `python scripts/perf_ui.py` | UI-бенчмарк 2–10 000 полей | `docs/reports/perf_ui.json` |
| `python scripts/security_check.py` | CSP, capabilities, XSS, fuzz, cargo audit | `docs/reports/security_report.json` |
| `python scripts/e2e_native.py 9333` | нативный E2E через CDP debug-сборки | `docs/reports/perf_native.json` |

Нативный E2E требует debug-сборку: `cargo build --manifest-path platforms/windows/Cargo.toml`
(удобно с `CARGO_TARGET_DIR`), затем запуск `FiduceAgro.exe` с переменной
`FIDUCE_AGRO_CDP_PORT=9333`.

Итоговые документы:

- `docs/reports/FINAL_REPORT.md` — сводный отчёт;
- `docs/reports/SCIENTIFIC_VALIDATION.md` — научно-обоснованный отчёт;
- `docs/reports/ML_QUALITY.md` — качество и сравнение ML;
- `docs/reports/PERFORMANCE.md` — производительность и потребление ресурсов;
- `docs/reports/STABILITY_SECURITY.md` — устойчивость, безопасность, ограничения;
- `docs/ANDROID_TEST_PLAN.md` — проверка APK и чек-лист ручного теста на устройстве;
- `docs/CHANGELOG.md` — изменения версий.

## Данные и ограничения

- Коэффициенты 0,70–1,15 — учебные экспертные допущения (не калиброваны по полевым опытам).
- Цены, издержки, площади и базовые урожайности демо-полей — учебные значения;
  региональная статистика (пшеница 6,49 т/га, подсолнечник 1,93 т/га) приведена
  отдельно в `fiduce-agro/parameters.csv` со ссылками на источники.
- NDVI вводится вручную и не участвует в расчёте урожайности; БПЛА/спутники не подключены.
- ML-выборка синтетическая/шаблонная; метрика holdout характеризует её, а не произвольные
  реальные запросы. Независимый набор из 111 фраз проверяет контракт ответа (намерение,
  поля, инструмент, задачи, уточнения), а не качество свободного диалога. Советник не
  является генеративной языковой моделью.
- Для калибровки по реальным историческим данным в репозитории нет таблицы наблюдений
  «год/регион/культура → урожайность» с погодными/почвенными/агротехническими признаками;
  статус и требования зафиксированы в `docs/reports/scientific_data_audit.json`.
- APK проверен статически (подпись v2, ARM64, версия, отсутствие INTERNET); на физическом
  Android-устройстве в среде сборки не запускался — чек-лист в `docs/ANDROID_TEST_PLAN.md`.
- Приложение не содержит сетевых запросов и телеметрии; состояние хранится локально
  в `app_data_dir` (Windows: `%APPDATA%\ru.rgau.fiduceagro\state.json`).

## Хранилище и совместимость

Формат состояния — JSON со `schema_version = 2`; миграции выполняются при загрузке.
Запись атомарная (`tmp` + `rename`), предыдущая валидная версия сохраняется в `state.json.bak`.
Если основной файл повреждён или удалён, данные восстанавливаются из `.bak`; повреждённая
копия сохраняется рядом как `state.corrupt-<timestamp>.json` для диагностики.

## Git-процесс

1. `git pull` перед началом работы.
2. Ветка `feature/rust-core-desktop` для изменений; `main` — стабильная.
3. Коммиты после прохождения проверок, затем `git push` и pull request.
