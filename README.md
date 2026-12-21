# AgroCalculator — Fiduce Agro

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
  datasets/   учебная выборка 1920 фраз (8 классов)
  training/   генерация датасета и обучение
  evaluation/ holdout 120 фраз, независимая оценка, сравнение моделей, аудит
scripts/      проверки, бенчмарки, сборка Windows/Android
docs/
  design-reference/   утверждённый референс и baseline (pixel-identical)
  reports/            отчёты о качестве, производительности, безопасности, ML
tests/        интеграционные и контрактные тесты ядра
examples/     bench_core (бенчмарк ядра), fuzz_core (фаззинг)
```

## Возможности

- Расчёт урожайности: `Y = max(0, Y_base) × K_soil × K_weather × K_seed × K_agro × K_scenario`,
  сбор `Q = Y × S`, экономика (выручка, затраты, прибыль, рентабельность).
- Демо-хозяйство: 2 поля, 200 га, 760 т; сценарии 0,80 / 1,00 / 1,15.
- Три проверки ТЗ (два участка, удвоение площади, пропуск фактора) — в UI и в ядре.
- ML-советник v2: классификация намерения по 96,67% на holdout (120 фраз), числа считает ядро.
- Motion-движок: появление карточек, счётчики, модалки/тосты, `prefers-reduced-motion`,
  завершение анимаций без «зависших» состояний.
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
| `cargo test --release` | 13 контрактных + 35 модульных тестов | — |
| `cargo test --test production_quality` | 13 тестов качества/устойчивости/хранилища | — |
| `cargo run --release --example bench_core` | скорость ядра, 2–10 000 полей | `docs/reports/perf_core.json` |
| `cargo run --release --example fuzz_core` | 15 500 фаззинг-кейсов | `docs/reports/fuzz_report.json` |
| `python scripts/scientific_validation.py` | независимый расчёт, чувствительность, источники | `docs/reports/scientific_validation.json` |
| `python ml/evaluation/evaluate_advisor.py` | независимая оценка ML v2 | `ml/evaluation/latest_report.json` |
| `python ml/evaluation/audit_model.py` | аудит утечки и чистого holdout | `ml/evaluation/data_audit.json` |
| `python ml/evaluation/compare_models.py` | сравнение 3 кандидатов | `ml/evaluation/model_comparison.json` |
| `python scripts/visual_regression.py` | пиксельная регрессия по baseline | `docs/reports/screenshots_report.json` |
| `python scripts/reference_check.py` | текущий UI ↔ оригинальный референс | `docs/reports/reference_check.json` |
| `python scripts/motion_check.py` | motion/reduced-motion/счётчики | `docs/reports/motion_report.json` |
| `python scripts/capture_screens.py` | 11 страниц desktop/mobile, JS-ошибки, советник | `docs/reports/screenshots_report.json` |
| `python scripts/perf_ui.py` | UI-бенчмарк 2–10 000 полей | `docs/reports/perf_ui.json` |
| `python scripts/security_check.py` | CSP, capabilities, XSS, fuzz, cargo audit | `docs/reports/security_report.json` |
| `python scripts/e2e_native.py 9333` | нативный E2E через CDP debug-сборки | — |

Итоговые документы:

- `docs/reports/FINAL_REPORT.md` — сводный отчёт;
- `docs/reports/SCIENTIFIC_VALIDATION.md` — научно-обоснованный отчёт;
- `docs/reports/ML_QUALITY.md` — качество и сравнение ML;
- `docs/reports/PERFORMANCE.md` — производительность и потребление ресурсов;
- `docs/reports/STABILITY_SECURITY.md` — устойчивость, безопасность, ограничения.

## Данные и ограничения

- Коэффициенты 0,70–1,15 — учебные экспертные допущения (не калиброваны по полевым опытам).
- Цены, издержки, площади и базовые урожайности демо-полей — учебные значения;
  региональная статистика (пшеница 6,49 т/га, подсолнечник 1,93 т/га) приведена
  отдельно в `fiduce-agro/parameters.csv` со ссылками на источники.
- NDVI вводится вручную и не участвует в расчёте урожайности; БПЛА/спутники не подключены.
- ML-выборка синтетическая/шаблонная; метрика 96,67% характеризует её, а не произвольные
  реальные запросы. Советник не является генеративной языковой моделью.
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
