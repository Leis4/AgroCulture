# Changelog Fiduce Agro

## 0.9.0-rc.1 — 22.12.2026 (Overnight engineering lab update)

### Motion & UX
- Задачи: уникальные строго возрастающие ID даже при добавлении в одну миллисекунду (`Date.now()` + коррекция по максимуму существующих ID); исправлено удаление/переключение «чужой» задачи; `task_ids_check.py` PASS.
- Отчёты: экспорт полей в CSV (`fiduce-fields.csv`, UTF-8 BOM, `;`, CRLF, корректное экранирование кавычек/точек с запятой, 12 колонок, значения из `calc(f)`); `fields_export_check.py` PASS.
- Советник: экспорт истории чата в TXT (`fiduce-chat.txt`: профиль, регион, число сообщений, вопросы/ответы с источниками; не меняет состояние); `chat_export_check.py` PASS.
- Задачи: кнопка «Очистить выполненные» (только при наличии отмеченных, подтверждение в модалке, отменяемо через undo); `task_ids_check.py` PASS.
- Задачи: фильтр «Все / Активные / Выполненные (N)» с `aria-pressed` и `role="group"`, пустое состояние «Нет задач в этом фильтре»; панель скрыта при пустом списке; `task_ids_check.py` PASS.
- Задачи: сводка на экране «Задачи» (`tasksSummary()` — `Всего задач: N · выполнено: X · осталось: Y`, `role="status"`/`aria-live="polite"`, скрыта при пустом списке); `task_ids_check.py` дополнен и PASS.
- Импорт резервной копии: живой счётчик под полем ввода (`Размер: N / 1 048 576 байт UTF-8`) с предупреждением «превышен лимит 1 МБ» и красной подсветкой при превышении; расчёт вынесен в общую `utf8Bytes()`; `import_undo_check.py` PASS.
- Импорт резервной копии: лимит 1 МБ (как `MAX_STATE_BYTES` в Rust) считается в байтах UTF-8 через `TextEncoder` (кириллица > 1 МБ отклоняется, ровно 1 048 576 байт принимается) и проверяется до `JSON.parse`; превышение отклоняется с toast «Резервная копия больше 1 МБ», диалог сообщает лимит; `import_undo_check.py` PASS.
- Импорт резервной копии: прежнее состояние сохраняется в историю отмены (undo/redo работают и для импорта), валидируется форма чата `[{q,a}]`, диалог сообщает о возможности отмены; `import_undo_check.py` PASS.
- Экспорт: имена скачиваемых файлов (чат TXT, поля CSV, отчёт TXT, резервная копия JSON) содержат локальную метку времени `YYYYMMDD-HHMM` (`exportName('fiduce-chat','txt')` → `fiduce-chat-20261222-0205.txt`); `chat_export_check.py` и `fields_export_check.py` фиксируют дату и проверяют имя.
- Советник: кнопка «К последнему сообщению» (прокрутка `#chatlog` к последнему видимому сообщению, включая отфильтрованный список; плавно при разрешённом motion, мгновенно при reduced-motion); `chat_scroll_check.py` PASS.
- Советник: поиск по истории чата (фильтр без перерисовки страницы, подсветка найденных фрагментов `<mark>` в видимых сообщениях с восстановлением исходного текста, счётчик «Найдено: N из M», сохраняет фокус при вводе); `chat_search_check.py` PASS.
- Советник: очистка истории чата с подтверждением, отменой и Undo/Ctrl+Z (state.chat сохраняется, кнопка показывает число сообщений); `chat_clear_check.py` PASS.
- Советник (JS-фолбэк): синхронизирована локальная база знаний (`KB_DATA`, `kbFind`/`kbAnswer`, источник/дата/ограничения); `kb_js_check.py` PASS.
- Доступность: aria-label у полей ввода и модальных окон, `a11y_check.py` PASS (24 проверки экранов).
- Единые CSS motion-токены (`--m-*`, `--ease-*`); направленный переход CTA
  `m-page-fwd`; плавное удаление задач; тактильный отклик иконок.
- Фирменный баннер `.hero`: одноразовое проявление `mHeroReveal`, лёгкий
  spatial response на pointer/CTA/scroll только на время жеста (≤5 px, GPU-
  transform), отключение при reduced-motion, saveData, battery ≤20% и скрытой
  вкладке; `IntersectionObserver` и cleanup.
- Liquid glass fallback: `@supports not (backdrop-filter)` и
  `prefers-reduced-transparency: reduce`.

### Rust core & performance
- `calc_field`: −36,5% времени (176,25 → 111,90 нс) за счёт одного расчёта
  `yield_per_hectare`; математика и защита от переполнения не изменены.
- `examples/bench_core.rs`: batch-наносекундные замеры с `black_box`, p50/p95/p99,
  компонентный разбор evaluate (2/1000 полей); `examples/mem_probe.rs` — профиль
  памяти ядра по этапам.
- Исследованы incremental-кэш и `opt-level=3`; профиль `z` сохранён, дизайн
  следующих оптимизаций зафиксирован в отчётах.

### Knowledge base & ML
- Локальная БЗ `knowledge/knowledge_base.json` (11 статей с id, темой,
  аудиторией, источником, датой, достоверностью, содержанием и ограничениями);
  встроена в Rust-ядро (`src/core/knowledge.rs`) и доступна советнику как
  инструмент `knowledge.kb_*`.
- Сравнение ML расширено до 5 алгоритмов (+ComplementNB, +hashed MLP32);
  выбранная hashed LogReg остаётся лучшей (holdout 97,5%, macro-F1 0,975).

### QA & release
- Новые проверки: `responsive_qa.py` (320–480 px, 0 overflow),
  `memory_stress.py` (1000 циклов, heap +64 КБ), `banner_motion_check.py`
  (11 проверок), `verify_android.py`.
- Пересобраны Windows EXE (3 282 944 Б) и Android APK (6 259 671 Б, v2 signed,
  без INTERNET, новый демо-ключ — требуется переустановка);
  `dist/checksums.sha256`, `dist/BUILD_INFO.json`, `dist/README_RU.md`.
- Отчёты overnight: `docs/reports/OVERNIGHT_LAB_REPORT.md`, `MOTION_SYSTEM.md`,
  `NANOSECOND_BENCHMARKS.md`, `INCREMENTAL_COMPUTATION.md`,
  `BINARY_ENGINEERING.md`, `MEMORY_REPORT.md`, `FRAME_PERF.md`, `MODEL_ML.md`,
  `KNOWLEDGE_BASE.md`, `ANDROID.md`, `RUNTIME_ENGINEERING.md`,
  `SCIENTIFIC_MODEL.md`, `HISTORICAL_VALIDATION.md`, `SCENARIO_ENGINE.md`,
  `CHART_ENGINE.md`, `GLOBAL_RESEARCH.md`, `CODE_QUALITY.md`,
  `DESIGN_REFERENCE_LOCK.md`; журнал — `docs/journal/`.

## 0.9.0-rc.1 — 21.12.2026 (Phase 3: premium polish & release candidate)

### Интерфейс и UX
- Демо-режим (`Ещё → Демо-режим` или `?demo=1`): маршрут показа из 6 шагов,
  3 контрольные проверки (вход / ожидание / факт), быстрые действия «удвоить площадь
  поля 1» и «показать пропуск данных» с возможностью отмены.
- Undo/Redo изменений полей, задач, настроек и ответов советника (до 20 шагов,
  кнопки в «Настройки»/«Ещё» и Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z; история не сохраняется
  на диск и очищается при сбросе примера).
- Валидация формы поля: обязательное имя, конечные неотрицательные числа,
  площадь ≤ 1 000 000 га, коэффициенты 0…3 или пустое значение; ошибки показываются
  тостом и не меняют состояние.
- Модальные окна: `role="dialog"`, `aria-modal`, автофокус, ловушка Tab, закрытие по
  Escape и плавной анимации, возврат фокуса на элемент-инициатор.
- Тосты `role="status" aria-live="polite"`; `:focus-visible`; `touch-action: manipulation`.

### Motion
- Плавное открытие и закрытие модалок (fade + scale, 130 мс).
- Отрисовка линий графика (`pathLength`/stroke-dashoffset), анимация полос сценариев.
- Появление строки новой задачи с мягкой подсветкой; плавное раскрытие блока
  «Как читать коэффициенты» (`grid-template-rows: 0fr → 1fr`).
- Переход между экранами (fade+slide 4 px), микроанимации кнопок, hover карточек.
- `enhanceMotion()` запускается в `requestAnimationFrame` после отрисовки — меньше
  пиковых кадров при переходах; `prefers-reduced-motion` полностью отключает анимации,
  статическая композиция главного экрана остаётся попиксельно равной baseline.

### ML-советник
- Единая нормализация токенов в Python (`ml/normalization.py`), Rust (`ml.rs`) и JS
  (`app.html`), паритет закреплён тестом и `tokenizer_parity.json`.
- Модель переобучена (1920 фраз, 8 классов, 130 893 байта, OOF 98,75%).
- Доменные фолбэки и правила: разговорные формы, опечатки команд только рядом с
  маркером задачи, падежи/культуры, вопросы по полю (урожай/экономика), численный
  погодный сценарий только при явном изменении/процентах, уточнения для неполных и
  внедоменных запросов, составные запросы `A и B` / `A; B`.
- Исправлены ложные срабатывания: «что с северным полем» больше не открывает список
  задач, «объясни прогноз» показывает разбор поля, «проверить» не считается вопросом
  «верить коэффициентам»; `fmt2` сохраняет два знака (4,30 / 3,05).
- Независимый набор 111 запросов: 111/111 по контракту ответа
  (`ml/evaluation/independent_report.json`), сырой классификатор 88,89% на 54
  размеченных кейсах; holdout 116/120 = 96,67%. Исправлено ошибочное ожидание f06
  (412,8 т вместо 656,8 т, см. `meta.notes` набора).

### Производительность
- Замер на реальном дисплее 90 Гц: p50 11,1 мс, p95 ≤ 11,3 мс во всех шести сессиях,
  missed frames 1–4 из ~150–300 кадров, long tasks 0; клик→кадр p95 11,5 мс,
  ввод→кадр p95 11,5 мс (`docs/reports/perf_frame.json`).
- Release EXE из пути с пробелами/кириллицей: окно 304 мс (холодный) / 26,5 мс
  (повторный, до полной отрисовки WebView2), RSS ~341–353 МБ на 7 процессов,
  Private 161–223 МБ, покой 0,78–2,73% одного ядра, GPU 0% в покое
  (`docs/reports/perf_native_system.json`).

### Наука и данные
- `scripts/data_sufficiency.py`: в репозитории нет пригодной исторической таблицы
  урожайности (статус `insufficient`); сформулированы требования к калибровке
  (`docs/reports/scientific_data_audit.json`).
- Независимые численные проверки сценариев и формулы сохранены/перепроверены.

### Android
- APK пересобран: `ru.rgau.fiduceagro`, versionCode 9000, versionName 0.9.0-rc.1,
  minSdk 24, targetSdk 36, только arm64-v8a, без `INTERNET`, подпись v2 подтверждена,
  сертификат SHA-256 `9eae5ff50137e1db1b0d48fb2a8130c40dd29b9904b34004dd37cece0a326668`
  (демонстрационный ключ). Статическая проверка — `docs/reports/android_verification.json`;
  ручной чек-лист для устройства — `docs/ANDROID_TEST_PLAN.md` (в среде нет
  устройства/AVD, запуск на Android не выполнялся).

### Релизная инженерия
- Версия `0.9.0-rc.1` в `Cargo.toml`, `platforms/windows/Cargo.toml`,
  `platforms/windows/tauri.conf.json`, UI, отчётах.
- Артефакты и контрольные суммы:

| Артефакт | Размер, Б | SHA-256 |
|---|---:|---|
| `dist/windows/FiduceAgro.exe` | 3 255 808 | `BD5DBF123845AEA0766CEEF27BEF0536366D20D12E6896064A276C87F57EFA74` |
| `dist/android/FiduceAgro.apk` | 6 232 743 | `351FF04934A0579DDB63E465BC71B69C11A6703F989726DD4925ED4054513C46` |
| `dist/desktop/index.html` | 230 452 | `562F715D2C44F02F58D994CA4F0264BC4514B8DFDA38FB677DA5B0A3A985B5A8` |
| `fiduce-agro/FiduceAgro.html` | 229 392 | `5717A7FEBCC8D4EE00FD2440A115341995D0CEE9A7DA8517371E3884BCD48C12` |

- Полный манифест и сводка проверок: `docs/reports/release_manifest.json`.
- Известные ограничения: EXE без Authenticode; APK на устройстве не запускался;
  drones/спутник не подключены; исторические данные для калибровки отсутствуют.

## 0.2.0 — Phase 2
- Rust-ядро, Tauri-приложение Windows, Android APK, ML-советник v2, motion-движок,
  отчёты о качестве, производительности, безопасности и визуальной регрессии.
