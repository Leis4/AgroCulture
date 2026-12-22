# Fiduce Agro

Автономный офлайн-советник для фермера: расчёт урожайности и экономики поля,
пять погодных сценариев, проверка исходных данных, ML-классификатор интентов,
база знаний и задачи.

Ядро — Rust, интерфейс — один автономный HTML-файл, оболочки — Tauri 2
(Windows/WebView2 и Android/WebView). Приложение работает без интернета.

## Fiduce Intelligence: локальная LLM + расчётное ядро

Помощник работает гибридно: урожайность, экономика, риски, задачи и пять сценариев
считаются в Rust-ядре и передаются модели как типизированный снимок. Локальная LLM
(llama.cpp, Qwen2.5-1.5B-Instruct GGUF, лицензия Apache-2.0) ведёт свободный диалог
и объясняет ответы. Без модели приложение мгновенно переходит в расчётный режим.

Числовые вопросы всегда отвечает ядро — LLM не пересчитывает числа.

- Подробности, лицензии и проверка: `docs/LLM_INTEGRATION.md`.
- Windows: модельный пакет `dist/models/FiduceAgro-llm-windows-x64.zip` (движок + веса)
  кладётся в `dist/windows/llm/`.
- Android: нативные библиотеки LLM входят в APK (`arm64-v8a`), веса не входят и
  кладутся в `Android/data/ru.rgau.fiduceagro/files/llm/model.gguf`.

## Структура

```text
docs/        PROJECT_JOURNAL.md, TECHNICAL_REPORT.md, CHANGELOG.md, LLM_INTEGRATION.md, evidence.json
platforms/   Tauri-оболочка Windows + Android (Cargo.toml, tauri.conf.json, src/)
src/         ядро (core/), app.html, bridge.js, build.py, qa.py, ml.py, data/
tests/       интеграционные тесты Rust и эталонные скриншоты

cargo test

python src/qa.py list
python src/qa.py core
python src/qa.py all

python src/ml.py eval
python src/ml.py audit
python src/ml.py independent
python src/ml.py compare
python src/ml.py train

python src/build.py ui
python src/build.py windows
python src/build.py android
python src/build.py verify-android
python src/build.py manifest
python src/build.py submission

Данные и региональные ориентиры
Базовые справочные значения урожайности по регионам хранятся в src/data/ и
подключаются в UI при сборке как REGIONAL_YIELD_DATA. В docs/ лежит только
документация, отчёты и журнал изменений. Погодные сценарии и коэффициенты —
экспертные и учебные ориентиры, требующие калибровки по полевым данным.

Состояние
Текущая версия — 1.1.0: Rust-ядро, UI-проверки, ML-аудит, визуальная регрессия,
сборка Windows/Android и интеграция локальной LLM подтверждены.
Ограничения и история решений — в docs/TECHNICAL_REPORT.md и docs/CHANGELOG.md.

Ограничения
Приложение не заменяет агронома и не даёт гарантий урожая. Синтетические обучающие
данные ML и приближённые ставки явно помечены в отчётах. Коэффициенты и пороги
состояния полей требуют полевой проверки; спутниковые снимки и БПЛА не подключены.