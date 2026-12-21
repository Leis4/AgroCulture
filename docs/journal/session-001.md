# Session 001 — 22.12.2026 (overnight/ultimate-lab)

- 00:00 Проверено состояние: `feature/rust-core-desktop` на `46cba4b`, PR #2.
  Создана ветка `overnight/ultimate-lab`. Baseline: desktop/mobile PNG
  7b6091324f0b8495 / 17cb0eccbf7c6bbb (SHA-256). Оригинальный вложенный
  референс недоступен — см. blocker; пиксельная сверка идёт с сохранённым baseline.
- 00:05 Motion: CSS-токены `--m-*`/`--ease-*`, баннер `.hero` на одном GPU-слое
  (`mHeroReveal` 520 ms, pointer/scroll до ±5 px без idle-цикла), переход CTA
  `m-page-fwd`, удаление задач с collapse, liquid-glass fallback и
  `prefers-reduced-transparency`. Visual regression: 0 px; motion_check PASS.
- 00:10 Добавлены `scripts/banner_motion_check.py` (11 проверок PASS),
  `scripts/responsive_qa.py` (320–480 px, 12 экранов, 0 overflow/offenders PASS),
  `scripts/memory_stress.py` (1000 переключений, heap +64 КБ PASS).
- 00:15 Rust bench переписан на batch-наносекундные замеры с `black_box` и
  компонентным разбором (`examples/bench_core.rs`). `calc_field` переиспользует
  одно вычисление урожайности: 176,3 → 111,9 нс (тот же прогон методики);
  все 51+ тест PASS. `examples/mem_probe.rs`: 2 поля 4,48 МБ, 1000 полей 8,81 МБ,
  10000 полей 43,25 МБ, после drop 5,25 МБ. Эксперимент opt-level=3:
  evaluate_1000 5,76 мс vs 11,38 мс, но бинарник примера +37%; оставлен opt-level=z.
- 00:20 ML: сравнение расширено до 5 кандидатов (+ComplementNB, +hashed MLP 32).
  Выбранный hashed LogReg лучший: holdout 97,5% / macro-F1 0,975, ~295 КБ JSON
  (фактический model.json 130,9 КБ), 0,270 мс/фраза в Python. MLP хуже и в 5 раз больше.
- 00:25 Добавлена локальная база знаний `knowledge/knowledge_base.json` (11 статей)
  и `src/core/knowledge.rs`; советник ищет по ключевым фразам (tool `knowledge.kb_*`)
  с источником, датой, достоверностью и ограничениями. Тесты: 7 unit + 35 contract
  + 16 production PASS.
- 00:30 Собраны Windows EXE (3 282 944 Б) и Android APK (6 259 671 Б, v2 signed,
  новый demo key). `scripts/verify_android.py` PASS. `release_manifest.py`
  генерирует `dist/checksums.sha256`, `dist/BUILD_INFO.json`, `dist/README_RU.md`.
- 00:32 Прогоны после сборки: UI E2E 20/20 PASS, reference check 0 px PASS,
  visual regression PASS, motion PASS, banner PASS, responsive PASS, memory PASS,
  security PASS, frame perf PASS (90 Hz, long=0), native E2E `NATIVE_E2E_OK`
  (debug build, CDP 9333), native system perf cold window 66,1 мс.
- Следующий шаг: финальные отчёты, changelog, commit/push, обновление PR #2.

## Автоцикл 01:10 — Accessibility
- Добавлены aria-label трём полям ввода (главная, задачи, советник); модальное окно получает aria-label из первого заголовка контента (fallback «Диалоговое окно»).
- Новый `scripts/a11y_check.py`: 12 экранов × desktop/mobile (24), доступные имена контролов, alt, tabindex, landmarks, тост role=status, модалка aria-modal+label+focus — PASS.
- Проверки: cargo test 58/58, e2e_ui 20/20, reference 0 px, motion PASS; пересобраны EXE/APK (SHA-256 EXE EF53E44C…, APK 953D47AA…), release_manifest обновлён.
- Следующий кандидат: история/поиск по чату советника или синхронизация БЗ в JS-фолбэк.

## Автоцикл 01:18 — JS Knowledge Base parity
- `MODEL_DATA`-подобная подстановка `KB_DATA` в `build_desktop_ui.py`/`pack.py`;
  `kbNorm`/`kbFind`/`kbAnswer` повторяют Rust-поиск по ключевым фразам с
  источником/датой/достоверностью/ограничениями; `askForm` использует БЗ до
  `advice(intent)`, но после явных задач и не перехватывает вопросы с номером поля.
- Новый `scripts/kb_js_check.py` PASS: 11 статей = 11, NDVI и pH отвечают с
  источником, числовой вопрос о поле не перехвачен, явная задача добавляется.
- Проверки: e2e_ui 20/20, reference 0 px, motion/banner/a11y/responsive PASS;
  пересобраны EXE 3 286 528 Б SHA-256 `DEC44A0D…` и APK 6 263 143 Б
  SHA-256 `670F644B…`, verify PASS, release_manifest обновлён (22 отчёта).
- Следующий кандидат: поиск по истории чата советника или экспорт отчёта в файл.

## Автоцикл 01:24 — Очистка истории чата
- В «Советник» добавлена кнопка «Очистить историю (N)» (только при непустом чате), подтверждение через существующее модальное окно, отмена, Undo/Ctrl+Z и toast «История чата очищена».
- Найдено и учтено: JS-ответы `askForm` сохраняются через `save()` вне undo-стека, поэтому `clearChat()` пушит снимок в `pushUndo` явно — Undo возвращает чат.
- Новый `scripts/chat_clear_check.py` PASS: 2 вопроса → отмена сохраняет → подтверждение очищает → Undo возвращает; пустой чат без кнопки.
- Проверки: e2e_ui 20/20, reference 0 px, motion/a11y PASS; пересобраны EXE 3 286 528 Б SHA-256 `5E64483A…` и APK 6 263 319 Б SHA-256 `F0DDCA44…`, verify/манифест обновляются.
- Следующий кандидат: поиск по истории чата или экспорт отчёта в TXT/JSON из экрана «Отчёты».

## Автоцикл 01:29 — Поиск по истории чата
- В «Советник» добавлена строка поиска `#chatSearch` (type=search, aria-label) + счётчик `role=status`; каждая пара сообщений обёрнута в `.chatpair` с `data-text` (вопрос+ответ в нижнем регистре).
- `filterChat(q)` только переключает `hidden` у пар — без перерисовки DOM и потери фокуса; `.chatpair` сохраняет выравнивание сообщений пользователя вправо (проверено `reference_check` 0 px и responsive PASS).
- Новый `scripts/chat_search_check.py` PASS: NDVI → 1 из 2, кислотность → 1 из 2, отсутствующий запрос → 0 из 2, пустой → 2 из 2; ввод с клавиатуры сохраняет фокус.
- Проверки: e2e_ui, reference 0 px, a11y 24, chat_clear, kb_js, responsive PASS; пересобраны EXE 3 286 528 Б SHA-256 `083B28D8…` и APK 6 263 575 Б SHA-256 `AA3A5627…`, verify/манифест обновлены (24 отчёта).
- Следующий кандидат: подсветка найденных фрагментов или кнопка «К последнему сообщению».

## Автоцикл 01:34 — Тесты эквивалентности calc_field
- Добавлены 2 unit-теста в `src/core/yield_model.rs`: 4000 детерминированных кейсов (включая 0, отрицательную площадь, NaN/Inf базы/площади/коэффициентов/сценария, отсутствующие soil/weather) проверяют бит-в-бит равенство `calc_field.y/.t` с `yield_per_hectare`/`field_volume`, конечность и границы `0..=MAX_YIELD`, совпадение `missing`; отдельный тест полного поля без отсутствующих факторов.
- Это фиксирует корректность overnight-оптимизации (одно вычисление урожайности) и защищает от будущих регрессий.
- `cargo test --release --lib`: 9 passed (было 7); contract/production без изменений. Продуктивный код не менялся, поэтому EXE/APK предыдущего цикла остаются актуальными (без пересборки).
- Следующий кандидат: property-тест на `evaluate`/сценарии или экспорт чата в TXT.

## Автоцикл 01:40 — Экспорт истории чата в TXT
- В «Советник» добавлена кнопка «Скачать чат (TXT)» при непустом чате; `chatText()` формирует заголовок «Fiduce Agro — история чата», профиль, регион, число сообщений и упорядоченные пары «Вопрос/Ответ» (включая источники БЗ); `downloadText('fiduce-chat.txt', …)`.
- Новый `scripts/chat_export_check.py` PASS: кнопка скрыта при пустом чате; имя/MIME, заголовок, порядок вопросов, наличие «Источник:»/«Ограничения:», неизменность `state.chat`.
- Проверки: e2e_ui, reference 0 px, a11y 24, chat_search, chat_clear PASS; пересобраны EXE 3 287 040 Б SHA-256 `7086E185…` и APK 6 263 703 Б SHA-256 `99EDE0B7…`, verify/манифест (25 отчётов).
- Следующий кандидат: подсветка результатов поиска по чату или экспорт отчёта с датой в имени файла.

## Автоцикл 01:43 — Экспорт полей в CSV
- На экране «Отчёты» добавлена кнопка «Поля CSV» (`downloadFieldsCsv`): файл `fiduce-fields.csv`, MIME `text/csv;charset=utf-8`, UTF-8 BOM, разделитель `;`, CRLF, 12 колонок (поле, культура, площадь, урожайность/сбор из `calc(f)`, база, 4 коэффициента, цена, затраты).
- `csvCell` экранирует `;`, кавычки и переводы строк удвоением кавычек — Excel/российская локаль открывают без ручной настройки; пустой список полей даёт toast без скачивания.
- Новый `scripts/fields_export_check.py` PASS: имя/MIME/BOM/CRLF, 3 строки, 12 колонок, название `Поле; "тест"` восстановлено парсером CSV, числа совпадают с `calc(f)`, состояние не мутировано.
- Проверки: e2e_ui, reference 0 px, a11y 24 PASS; пересобраны EXE 3 287 040 Б SHA-256 `1C787395…` и APK 6 264 023 Б SHA-256 `FB493418…`, verify/манифест (26 отчётов).
- Следующий кандидат: подсветка результатов поиска по чату или экспорт отчёта в файл с датой.

## Автоцикл 01:48 — Уникальные ID задач
- Найден реальный дефект JS-резерва: `addTask` использовал `id=Date.now()`, поэтому две задачи, добавленные в одну миллисекунду (двойной вызов `askForm`, быстрый ввод, импорт/массовое добавление), получали одинаковый id; `deleteTask`/`toggleTask` по id затрагивали обе.
- Исправлено: `id = max(Date.now(), max_существующих_id + 1)` — ID строго возрастают и остаются уникальными без изменения формата состояния.
- Новый `scripts/task_ids_check.py` PASS (с замороженным `Date.now()`): пустой текст отклоняется, 3 задачи за одну мс получают id ...000/001/002, удаление второй удаляет ровно одну, переключение третьей переключает ровно одну, текст обрезается до 300 символов.
- Проверки: e2e_ui, reference 0 px, a11y 24, chat_search PASS; пересобраны EXE 3 287 040 Б SHA-256 `F32D0960…` и APK 6 264 023 Б SHA-256 `14383B70…`, verify/манифест (27 отчётов).
- Следующий кандидат: подсветка результатов поиска по чату или дата в именах экспортируемых файлов.
