# Fiduce Agro

Автономный офлайн-советник для фермера: расчёт урожайности и экономики поля,
пять погодных сценариев, проверка исходных данных, ML-классификатор интентов,
база знаний и задачи. Ядро — Rust, интерфейс — один автономный HTML-файл,
оболочки — Tauri 2 (Windows/WebView2 и Android/WebView).

## Структура

```text
docs/        PROJECT_JOURNAL.md, TECHNICAL_REPORT.md (свод 24 текстовых отчётов), CHANGELOG.md, evidence.json
platforms/   Tauri-оболочка Windows + Android (Cargo.toml, tauri.conf.json, src/)
src/         ядро (core/), app.html, bridge.js, build.py, qa.py, ml.py, data/
tests/       интеграционные тесты Rust и эталонные скриншоты
```

- `src/core/` — вычислительное ядро: `model`, `yield_model`, `engine`, `economics`,
  `analytics`, `advisor`, `ml`, `knowledge`, `storage`, `validation`, `checks`.
- `src/data/` — единые данные: `model.json`, `ml.json` (train/holdout/independent/parity),
  `knowledge_base.json`, `parameters.csv`, изображения.
- `src/build.py` — сборка UI, Windows, Android, манифеста и конкурсного пакета.
- `src/qa.py` — единый набор QA/E2E/визуальных/научных проверок.
- `src/ml.py` — обучение, оценка, аудит и сравнение ML-советника.

## Команды

```powershell
cargo test

python src/qa.py list          # список проверок
python src/qa.py core          # основной набор QA
python src/qa.py all           # все проверки (включая тяжёлые)

python src/ml.py eval          # оценка на holdout
python src/ml.py audit         # аудит данных и качества
python src/ml.py independent   # независимый набор фраз
python src/ml.py compare       # сравнение базовых моделей
python src/ml.py train         # переобучение model.json (детерминированность не гарантируется)

python src/build.py ui         # dist/desktop/index.html + dist/FiduceAgro.html
python src/build.py windows    # dist/windows/FiduceAgro.exe
python src/build.py android    # подписанный ARM64 APK (нужны FIDUCE_KEYSTORE* переменные)
python src/build.py verify-android
python src/build.py manifest   # dist/release_manifest.json + checksums.sha256
python src/build.py submission # конкурсный пакет submission/ (PDF + ZIP)
```

Отчёты проверок пишутся в `dist/qa/` (в git не входят; актуальный срез —
`docs/evidence.json`), скриншоты — в `dist/screenshots/`.

## Состояние

Release candidate `0.9.0-rc.1`: Rust-ядро и тесты проходят, UI-проверки,
ML-аудит, визуальная регрессия и сборка конкурсного пакета подтверждены.
Ограничения и история решений — в `docs/TECHNICAL_REPORT.md` и `docs/CHANGELOG.md`.

Следующий крупный этап (только по явному поручению, без автозапуска):
интеграция реальной локальной LLM через `llama.cpp` с офлайн-моделью,
Rust FFI и проверяемым fallback на детерминированный советник.

## Ограничения

Приложение не заменяет агронома и не даёт гарантий урожая; синтетические
обучающие данные ML и приближённые ставки явно помечены в отчётах.

## Fiduce Intelligence: локальная LLM + расчётное ядро

Помощник работает гибридно: урожайность, экономика, риски, задачи и пять сценариев
считаются в Rust-ядре и передаются модели как типизированный снимок; локальная LLM
(llama.cpp, Qwen2.5-1.5B-Instruct GGUF, лицензия Apache-2.0) ведёт свободный диалог
и объясняет ответы. Без модели приложение мгновенно переходит в расчётный режим.
Числовые вопросы всегда отвечает ядро — LLM не пересчитывает числа.

- Подробности, лицензии и проверка: `docs/LLM_INTEGRATION.md`.
- Windows: модельный пакет `dist/models/FiduceAgro-llm-windows-x64.zip` (движок + веса)
  кладётся в `dist/windows/llm/`.
- Android: нативные библиотеки LLM входят в APK (arm64-v8a), веса не входят и
  кладутся в `Android/data/ru.rgau.fiduceagro/files/llm/model.gguf`.
- QA: `python src/qa.py all`, `python src/build.py verify-android`.
