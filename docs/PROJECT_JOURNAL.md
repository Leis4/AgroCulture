# Fiduce Agro — журнал проекта

## 1.1.1 — последний hotfix (2026-12-22)

- Исправлена кнопка сброса контрольного примера (`resetConfirm()`), обновлены ссылки
  на региональную статистику в CSV, параметрах и интерфейсе; 14 значений не менялись.
- Мутации состояния и нативное сохранение блокируются на время генерации LLM;
  CSV-экспорт защищён от формул Excel; `verify-android` проверяет наличие
  `lib/arm64-v8a/libfiduce_agro_lib.so` внутри APK.
- `control_doc()` приведён к конкурсному формату: вход, ожидание и факт для трёх
  проверок, экономика и учебный пример хранилища (760 − 600 = 160 т).
- `cargo test`: 68 тестов, 0 падений. Целевые QA `fields_export`,
  `scientific_validation`, `hotfix_111_checks`: PASS; критических JS-ошибок нет.
- Windows EXE и Android APK 1.1.1 пересобраны; `verify-android`: PASS; запуск EXE
  проверен (процесс жив после 6 с). Лицензии llama.cpp, GGML и Qwen —
  в `THIRD_PARTY_NOTICES.md`.
- Ограничение: PDF Росстата из этой среды недоступны (таймаут соединения),
  страницы по ссылкам онлайн не сверены; URL взяты из аудита.

## 1.1.0 — финальная сдача (2026-12-22)

- Завершена интеграция `final-integration` в `main`: региональные ориентиры
  урожайности Краснодарского края и Татарстана за 2024 год, выбор региона/культуры,
  мониторинг полей, чек-листы, задачи, экспорт отчётов TXT/CSV и печать PDF.
- Сохранены локальная LLM Fiduce Intelligence, пять погодных сценариев, ручной ввод
  культуры и урожайности, офлайн-работа и утверждённый дизайн.
- Сборки Windows, Android и HTML пересобраны из итогового `main` с версией 1.1.0;
  подписи APK, тесты Rust/ML/QA и проверки автономности — PASS.
- Релиз: `v1.1.0`; предыдущий `v1.0.0` сохранён как резервный.

## 1.0.0 — сдача (2026-12-22)

- Fiduce Intelligence стал реальной локальной LLM: llama.cpp b13604 (C++ обёртка) +
  Qwen2.5-1.5B-Instruct GGUF; Rust-ядро поставляет типизированные инструменты и
  числа, LLM — свободный диалог; fallback на ядро мгновенный.
- Windows EXE и Android APK 1.0.0 подписаны; модельный пакет для Windows и zip
  нативных библиотек Android лежат в `dist/models/`; веса в APK отсутствуют.
- Проверки: `cargo test` — все PASS, `python src/qa.py all` — PASS,
  `python src/build.py verify-android` — PASS, реальный прогон LLM — `[source: llm]`.
- Документация: `docs/LLM_INTEGRATION.md`, `docs/llm_runtime_smoke.json`.
- Следующий шаг (вне сдачи): ручная вычитка текстов на реальном Android-устройстве,
  калибровка коэффициентов ядра на полевых данных.

## Состояние на 2026-12-22 (сессия консолидации)

Проект радикально сокращён до четырёх основных каталогов: `docs/`, `platforms/`,
`src/`, `tests/`. Исторические отчёты объединены в `docs/TECHNICAL_REPORT.md`,
машиночитаемые результаты — в `docs/evidence.json`.

### Что изменено

- **Rust-ядро:** 16 модулей объединены в 12 без изменения API поведения:
  `format.rs → yield_model.rs`, `scenarios.rs → engine.rs`,
  `tasks.rs + reports.rs → analytics.rs`; внешние импорты обновлены.
- **ML:** `ml/` и `fiduce-agro/model.json` объединены в `src/ml.py` и `src/data/`.
  Доступны команды `python src/ml.py train|eval|audit|compare|independent|dataset`.
  Объединённый набор данных — `src/data/ml.json`.
- **QA:** 24 браузерных/измерительных скрипта объединены в `src/qa.py` с CLI
  и единым каталогом отчётов `dist/qa/`.
- **Сборка:** `scripts/*` и часть `fiduce-agro/*` объединены в `src/build.py`:
  `ui`, `windows`, `android`, `verify-android`, `manifest`, `submission`.
- **Платформы:** `platforms/windows/` поднят до `platforms/`.
- **Удалено:** дубликаты `FiduceAgro.html`, устаревшие `.exe/.apk` в исходниках,
  legacy Android Gradle-проект и скрипты, неиспользуемые изображения и промежуточные отчёты.

### Проверки

- `cargo test` — все тесты Rust-ядра проходят.
- `python src/ml.py eval/audit/independent/compare` — проходят.
- `python src/qa.py core` — основные браузерные и научные проверки проходят.
- `python src/build.py submission` — конкурсный пакет собирается (PDF 7 слайдов, ZIP).
- `python src/build.py verify-android` — проверка release APK.

### Следующий крупный этап

Только по явному поручению пользователя: интеграция реальной локальной LLM
через `llama.cpp` (офлайн-модель, Rust FFI, проверяемый fallback на
детерминированный советник). Автозапуск и автоматическое продолжение не выполнять.

### Машиночитаемое состояние

```json
{
  "project": "Fiduce Agro",
  "version": "0.9.0-rc.1",
  "session": "restructure-2026-12-22",
  "status": "restructured-and-verified",
  "structure": [
    "docs/",
    "platforms/",
    "src/",
    "tests/"
  ],
  "entry_points": {
    "qa": "python src/qa.py list | core | all",
    "build": "python src/build.py ui | windows | android | manifest | submission",
    "ml": "python src/ml.py train | eval | audit | compare | independent | dataset"
  },
  "next_major_step": "Интеграция реальной локальной LLM через llama.cpp (офлайн-модель, Rust FFI, проверяемый fallback на детерминированный советник). Не запускать без явного поручения пользователя."
}
```
