# Fiduce Agro — журнал проекта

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
