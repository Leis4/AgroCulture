# Fiduce Agro

Автономный офлайн-советник для фермера: расчёт урожайности и экономики поля,
пять погодных сценариев, проверка исходных данных, ML-классификатор интентов,
база знаний и задачи. Ядро — Rust, интерфейс — один автономный HTML-файл,
оболочки — Tauri 2 (Windows/WebView2 и Android/WebView).

## Демо участника 2

- [Офлайн-версия для браузера](dist/participant-2/FiduceAgro.html). Скачайте файл и откройте в браузере на ПК или телефоне.
- [Windows 10/11 x64](dist/participant-2/FiduceAgro-Windows-x64.exe). Портативный EXE открывает встроенную страницу в Edge, при его отсутствии — в браузере по умолчанию.
- [Android 8+ с актуальным WebView](dist/participant-2/FiduceAgro-Android.apk). APK с демонстрационной подписью, локальными данными и системным диалогом сохранения отчёта.

Для показа откройте «Поля», найдите Южное поле и нажмите «Чек-лист поля» или спросите советника «Что проверить на поле 2?». Отметьте замер выполненным, введите влажность 70 % НВ и пересчитайте прогноз. При исходных демо-параметрах поле и хозяйство перейдут из статуса «Требует внимания» в «В норме». Значение 25 % НВ показывает красный статус. В «Отчётах» доступны TXT и системная печать в PDF. NDVI можно ввести вручную, сетка на экране демонстрационная.

Пересобрать портативные версии можно без ключа релиза Tauri. Для Windows нужен Zig 0.14, для Android — JDK, Android SDK Build Tools и D8 с поддержкой вложенных классов, например R8/D8 8.7.18.

```sh
python platforms/portable/build.py windows --zig zig
python platforms/portable/build.py android --tools /path/to/build-tools --platform /path/to/android.jar --d8 /path/to/r8.jar
```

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
