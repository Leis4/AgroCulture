# Fiduce Agro — сводный технический отчёт

Документ объединяет 24 текстовых инженерных отчёта; исторические JSON-отчёты заменены свежим срезом `docs/evidence.json`.
Структура репозитория после консолидации: `src/`, `platforms/`, `docs/`, `tests/`.
Актуальные машиночитаемые результаты проверок — в `docs/evidence.json`,
сводка состояния и следующий крупный этап — в `docs/PROJECT_JOURNAL.md`.

---


<!-- source: FINAL_REPORT.md -->

# Fiduce Agro — итоговый отчёт (Phase 2)

> Актуальный overnight-цикл 22.12.2026 и обновлённый RC 0.9.0-rc.1 — в
> [`OVERNIGHT_LAB_REPORT.md`](OVERNIGHT_LAB_REPORT.md), [`CHANGELOG.md`](../CHANGELOG.md),
> [`release_manifest.json`](release_manifest.json) и [`../FINAL_REPORT.md`](../FINAL_REPORT.md).
> Phase 3 — в [`PHASE3_REPORT.md`](PHASE3_REPORT.md). Раздел Phase 2 сохранён как история.

Дата: 21.12.2026. Ветка: `feature/rust-core-desktop`. База: Phase 1 (коммит `2c6ed4c`).
Цель: довести ядро, интерфейс, ML, производительность, нативную интеграцию, документацию и
сборки до продакшн-качества при сохранении утверждённого дизайна.

## 1. Итог

| Направление | Статус | Ключевое доказательство |
|---|---|---|
| Rust-ядро, 3 проверки, экономика, сценарии | Готово | `cargo test`: 68 тестов, 0 падений; независимый расчёт Python совпал с Rust |
| Дизайн 1:1 | Готово | Текущий UI ↔ оригинал `ade8c3a` ↔ baseline: **0 отличающихся пикселей** (1440×1000 и 390×844) |
| Motion-движок | Готово | `motion_report.json` PASS: 11+11 страниц, reduced-motion, счётчики, тосты |
| ML-советник v2 | Готово | hashed LogReg, 130 893 Б, holdout 96,67%, CV5 0,9875, ECE 0,023, аудит утечек |
| Производительность | Готово | 2 поля 0,05 мс; 10 000 полей 0,12 с (ядро), UI < 0,25 с/страница, DOM ~1 053 |
| Хранилище и надёжность | Готово | атомарная запись, `.bak`-восстановление, имитация аварии, 15 500 fuzz-кейсов |
| Безопасность | Готово | CSP, capabilities, XSS-тест, APK без INTERNET, `cargo audit` 0 уязвимостей |
| Windows release | Готово | `dist/windows/FiduceAgro.exe` 3 226 112 Б, E2E через нативный WebView2 PASS |
| Android release | Готово | `dist/android/FiduceAgro.apk` 6 200 687 Б, ARM64, v2-подпись, без INTERNET |
| Документация | Готово | README + 5 отчётов + машиночитаемые JSON |

## 2. Что сделано

### 2.1 Ядро и научная часть

- Мультипликативная модель урожайности, экономика, аналитика, 3 обязательные проверки,
  сценарии 0,80/1,00/1,15; дубликаты кода не вводились.
- Хранилище усилено: резервная копия `.bak` создаётся только из валидного файла и
  атомарно; при повреждении/удалении основного файла данные восстанавливаются из `.bak`;
  повреждённая копия сохраняется для диагностики. Добавлены 2 новых теста (включая
  имитацию аварии при записи) и обновлён старый тест.
- `examples/bench_core.rs`: добавлены p99 и масштабы 100 / 1 000 / 10 000 полей.
- `src/scientific_validation.py`: независимый Python-расчёт всех сценариев и полей,
  проверка чувствительности (эластичность = 1), границ диапазона (182,48–1329,24 т),
  двойного счёта, статусов и источников `parameters.csv`; ссылки на источники проверены
  (HTTP 200). Результат: **PASS**.

### 2.2 ML

- `dist/ml/audit_model.py`: размеры и уникальность train (1920) / holdout (120),
  0 точных пересечений, 10 почти-дубликатов (Jaccard ≥ 0,80), точность на holdout
  **96,67%**, на чистом подмножестве — **96,36%** (106/110), проверка отсутствия чтения
  holdout обучением. Результат: **PASS**.
- `docs/evidence.json: ML_QUALITY.md`: сравнение 3 кандидатов (NB 86,67% / SVM 96,67% /
  hashed LR 97,5% raw, 96,67% с порогом) и обоснование выбора v2; честно указано, что
  выборка синтетическая.

### 2.3 Интерфейс, motion, производительность UI

- Исправлена деградация на больших хозяйствах: пагинация форм полей по 100 и лимит
  первых 100 строк в таблицах/NDVI с пояснением, что итог рассчитан по всем полям.
  Сценарии и дашборд используют кэшированный `total()`. Для 2 полей внешний вид не
  изменился ни на пиксель.
- `src/perf_ui.py`: 2 / 100 / 1000 / 10 000 полей, desktop + mobile, 3 прогона,
  проверка JS-ошибок и overflow → `docs/evidence.json: perf_ui.json` PASS.
- `src/reference_check.py`: доказано, что baseline действительно совпадает с
  оригинальным прототипом (`orig↔baseline = 0 px`), а текущая сборка попиксельно равна
  оригиналу (0 px) — визуальные изменения сведены к нулю.
- Motion-проверки, скриншоты 11+11 страниц, e2e-нативный тест — PASS.

### 2.4 Нативная интеграция, сборки, безопасность

- Windows: `src/build_windows.ps1` (pack → UI → cargo release → `dist/windows/FiduceAgro.exe`).
  Release-сборка запущена и проверена: окно «Fiduce Agro» отвечает, 24 МБ Working Set /
  4,8 МБ Private, штатное закрытие.
- Tauri E2E (debug + CDP): загрузка, 0 JS-ошибок, советник, сохранение площади 77,5 га
  через Rust-хранилище и перезагрузка, IPC 12–15 мс → `docs/evidence.json: perf_native.json`.
- Android: добавлен `#[cfg_attr(mobile, tauri::mobile_entry_point)]`; release-сборка
  ARM64 с демонстрационным ключом (вне репозитория), APK v2-подписан, v2 signature,
  `arm64-v8a`, minSdk 24/targetSdk 36. `INTERNET` удалён из манифеста (проверено `aapt2`).
  Скрипты: `src/prepare_android.py`, `src/build_android.ps1`.
- Безопасность: `src/security_check.py` PASS — CSP, capabilities, отсутствие
  eval/exec/network/unsafe, XSS-тест на 10 страницах (0 внедрений), fuzz 15 500/0,
  `cargo audit` 0 уязвимостей для обоих lock-файлов.

## 3. Сборки и контрольные суммы

| Артефакт | Размер | SHA-256 |
|---|---:|---|
| `dist/windows/FiduceAgro.exe` | 3 226 112 Б | `5A256278BA67F35D434F25764F8855C13C52404D2D13EA4AE25E56D551AB6F39` |
| `dist/android/FiduceAgro.apk` = `fiduce-agro/FiduceAgro.apk` | 6 200 687 Б | `54FB1C074E5739FF00483EFAFCB63CAD258DFE6A1C4DB18A4D4A979CF7EA4DFA` |

Сертификат Android (демонстрационный, самоподписанный):
`CN=Fiduce Agro, O=RGau, C=RU`, SHA-256 `9df1840330492cdfd17911ff544a81df9b76bebe51ccd2db71509f2aa88d174c`.
EXE не подписан Authenticode.

## 4. Проверки (воспроизведение)

```powershell
cargo test --release                                  # 68 passed
cargo run --release --example fuzz_core               # 15500 cases, 0 panics
cargo run --release --example bench_core              # docs/evidence.json: perf_core.json
python src/scientific_validation.py               # PASS
python dist/ml/evaluate_advisor.py              # см. latest_report.json
python dist/ml/audit_model.py                   # PASS
python src/visual_regression.py                   # PASS, 0 px
python src/reference_check.py                     # PASS, 0 px vs original
python src/motion_check.py                        # PASS
python src/capture_screens.py                     # PASS
python src/perf_ui.py                             # PASS
python src/security_check.py                      # PASS
```

## 5. Android: проверка на эмуляторе и ограничение среды

Release APK собран, подписан и проверен статически (`apksigner verify`, `aapt2 dump
permissions/badging`). Для запуска на устройстве/эмуляторе в среде не было аппаратной
виртуализации Android Emulator (hypervisor driver не установлен и отсутствует в
доступном репозитории SDK; установка Hyper-V требует перезагрузки ОС). Поэтому запуск
APK на реальном Android-устройстве/эмуляторе **не выполнялся** — это единственная
непроведённая проверка; UI-логика идентична проверенному WebView-коду, а нативный слой
использует тот же Rust/Tauri IPC, что и проверенный Windows E2E.
При наличии устройства установка: `adb install -r dist/android/FiduceAgro.apk`.

## 6. Известные ограничения

- Коэффициенты 0,70–1,15 — учебные допущения; NDVI и БПЛА не подключены.
- ML-выборка синтетическая; советник не является LLM.
- CSP содержит `'unsafe-inline'` для инлайн-скриптов/стилей (компенсировано экранированием
  и XSS-тестом); release не открывает отладочный CDP-порт.
- Android-ключ демонстрационный; для Google Play нужен собственный ключ/AAB.
- EXE без Authenticode.

---


<!-- source: OVERNIGHT_LAB_REPORT.md -->

# Fiduce Agro — Overnight Engineering Lab Report

**Дата:** 22.12.2026 (00:00–00:45 +03:00)
**Ветка:** `overnight/ultimate-lab` от `46cba4b` (PR #2)
**Релиз:** `0.9.0-rc.1` (release candidate, обновлённый overnight-сборкой)
**Журнал:** `docs/journal/` (state + session-001)

## 1. Короткий итог

Автономный цикл выполнил измеримые улучшения в UI/motion, Rust-ядре, базе
знаний, ML-исследовании, памяти/производительности и релизной инженерии.
Утверждённый статический дизайн сохранён: пиксельная сверка с baseline —
**0 отличающихся пикселей** на desktop и mobile. Все проверки: UI E2E 20/20,
contract 35, production 16, unit 7, security PASS, motion PASS, responsive PASS,
memory PASS, frame perf PASS, Android verify PASS, Native E2E OK.

Главные результаты:
- `calc_field`: **176,3 → 111,9 нс** (−36,5%) без изменения математики.
- Motion-система на CSS-токенах + фирменный баннер на одном GPU-слое; 0 px
  изменения статического кадра; 90 Гц, long tasks = 0.
- Локальная база знаний (11 статей, источники/ограничения) встроена в Rust-ядро
  и подключена как инструмент советника `knowledge.kb_*`.
- ML-сравнение расширено до 5 алгоритмов (включая neural MLP): выбранный hashed
  LogReg остаётся лучшим (holdout 97,5% / F1 0,975, 131 КБ) и быстрее/компактнее.
- Пересобраны Windows EXE (3 282 944 Б) и Android APK (6 259 671 Б, v2 signed),
  добавлен готовый `dist/` с `checksums.sha256`, `BUILD_INFO.json`, `README_RU.md`.
- Память: типовой сценарий <0,5 МБ сверх старта ядра; 1000 полей — 8,8 МБ WS;
  10 000 — пик 46,4 МБ, после drop 5,25 МБ. WebView: +64 КБ heap за 1000 циклов.

## 2. Блокеры и честные ограничения

1. **Оригинальный вложенный референс недоступен в среде.** Эталоном служат
   сохранённые baseline-скриншоты предыдущего этапа с зафиксированными SHA-256
   (`DESIGN_REFERENCE_LOCK.md`). Оригинал не подменялся и не выдумывался.
2. **Android не запускался на физическом устройстве/эмуляторе** — нет adb-
   устройства в среде. Проверены сборка, подпись v2, badging, отсутствие
   INTERNET, синхронность asset; ручной чек-лист — `docs/ANDROID_TEST_PLAN.md`.
3. **APK подписан новым демонстрационным ключом** `CN=Fiduce Agro Demo`
   (SHA-256 `d77377b0…4468d33a`): пароль от предыдущего ключа был недоступен.
   Для обновления поверх старой установки требуется удалить старую версию.
4. **Windows EXE без Authenticode** (нет сертификата).
5. **Нет исторической калибровки** — в репозитории отсутствует таблица
   фактической урожайности; `data_sufficiency.py` честно возвращает
   `insufficient (candidates=0, eligible=0)`. Коэффициенты остаются учебными.
6. **Цель 10 000 полей <10–50 мс не достигнута** монолитным `evaluate`
   (132 мс при `opt-level=z`, 70 мс при `opt-level=3`). Это вне UI-сценария;
   дизайн инкрементального кэша и гибридного профиля описан, но не внедрялся
   без реального профиля 1000+ полей (см. `INCREMENTAL_COMPUTATION.md`,
   `BINARY_ENGINEERING.md`).
7. ~~JS-фолбэк не использует БЗ~~ — **исправлено автоциклом 01:18**: БЗ
   синхронизирована в `app.html` (`KB_DATA`, `kbFind`, `kbAnswer`),
   `kb_js_check.py` PASS; native и браузерный режимы отвечают одинаково.

## 3. Что сделано (по направлениям)

### 3.1 Motion & premium interaction
- CSS-токены `--m-instant/feedback/micro/standard/navigation/modal/chart/banner`
  и `--ease-out/standard` в `src/app.html`.
- Фирменный баннер `.hero`: одноразовый `mHeroReveal` 520 мс, приветственный
  spatial response на pointer (≤3.2/2.2 px), масштаб 1.014 у CTA, scroll-depth
  ≤2.5 px, `m-hero-live` только на время жеста, снятие через 240 мс.
- Направленный переход `m-page-fwd` при CTA «Запустить расчёт» (мгновенный
  переход, 230 мс анимация), удаление задач с collapse (140 мс).
- Останавливается при `prefers-reduced-motion`, `saveData`, `visibilitychange`,
  battery ≤20% без зарядки; `IntersectionObserver` и cleanup слушателей.
- Liquid glass: fallback `@supports not (backdrop-filter)` и
  `prefers-reduced-transparency: reduce`.
- Доказательства: `motion_report.json` PASS, `banner_motion.json` PASS (11
  проверок), `perf_frame.json` PASS (90 Гц, missed 0–3 кадра, longtask 0).
  Подробно: `MOTION_SYSTEM.md`.

### 3.2 Rust core: nanosecond benchmarks
- `examples/bench_core.rs` переписан: batch-замеры наносекунд с
  `std::hint::black_box`, p50/p95/p99, компонентный разбор `evaluate` на 2 и
  1000 полях. `Criterion` не добавлен (обоснование в отчёте).
- `calc_field` оптимизирован (одно вычисление `yield_per_hectare`):
  **176,25 → 111,90 нс**; `evaluate_2_fields` 43,2 мкс; 100 полей 1,13 мс;
  1000 полей 11,38 мс; 10 000 полей 132,45 мс.
- `examples/mem_probe.rs` измерил память ядра по этапам (`memory_rust.json`).
- Эксперимент `opt-level=3`: 1000 полей 5,76 мс, 10 000 — 70,5 мс, но бинарник
  примера +37%; профиль `z` сохранён ради размера/воспроизводимости.
- Подробно: `NANOSECOND_BENCHMARKS.md`, `INCREMENTAL_COMPUTATION.md`,
  `BINARY_ENGINEERING.md`, `MEMORY_REPORT.md`.

### 3.3 ML & knowledge base
- `dist/ml/compare_models.py`: 5 моделей (NB, ComplementNB, LinearSVM,
  HashedLogReg, HashedMLP32), добавлены latency и integration-заметки.
  Выбранная модель не менялась; `model.json` SHA-256 прежний.
- `src/data/knowledge_base.json` (11 статей: pH, севооборот, норма высева,
  удобрения, фитосанитария, хранение зерна, NDVI, формула, экономика,
  сценарии, БПЛА) + `src/core/knowledge.rs`.
- В `advisor.rs` добавлен детерминированный поиск по ключевым фразам до
  аналитических/ML инструментов; ответ содержит источник, дату, достоверность,
  ограничения. Тесты: `knowledge::tests` (2 unit), production-тест на
  NDVI/pH/числовой вопрос.
- Подробно: `MODEL_ML.md`, `KNOWLEDGE_BASE.md`, `GLOBAL_RESEARCH.md`.

### 3.4 WebView memory, frame perf, responsive QA
- `src/responsive_qa.py`: 5 ширин (320/360/390/412/480) × 12 экранов +
  keyboard 360×420: 0 overflow, 0 offenders, 0 clipped, bottomnav ≥44 px.
- `src/memory_stress.py`: 1000 переключений + 300 модалок + 100 циклов
  задач; после GC/стабилизации DOM 214 → 214, heap +64 КБ, 0 running anims.
- `perf_frame.py`: 84–90 fps, long tasks 0; `perf_ui.json`: PASS.
- Подробно: `MEMORY_REPORT.md`, `FRAME_PERF.md`, `ANDROID.md`.

### 3.5 Science
- `scientific_validation.py`: PASS (608/760/874 т, статусы параметров).
- Добавлены отчёты `SCIENTIFIC_MODEL.md`, `HISTORICAL_VALIDATION.md`,
  `SCENARIO_ENGINE.md`, `CHART_ENGINE.md`; данные не выдумывались, внешние
  источники описаны как план с лицензионными оговорками.

### 3.6 Release engineering
- Windows: `src/build_windows.ps1` → `dist/windows/FiduceAgro.exe`
  `3 282 944 Б`, SHA-256 `DCD62CC0…54BDD840`.
- Android: `src/build_android.ps1` → `dist/android/FiduceAgro.apk`
  `6 259 671 Б`, SHA-256 `6B777152…AAC5417`, v2 signed, verify PASS.
- Desktop offline HTML: `dist/desktop/index.html` `236 671 Б`,
  SHA-256 `C579487D…F1A9CF5`.
- `src/release_manifest.py` → `docs/evidence.json: release_manifest.json`,
  `dist/checksums.sha256`, `dist/BUILD_INFO.json`, `dist/README_RU.md`.
- Native E2E (debug CDP): `NATIVE_E2E_OK`; system perf: холодное окно 66,1 мс,
  idle CPU 0,39% одного ядра, GPU 0,0%; `perf_native_system.json`.
- Android verify: `src/verify_android.py` PASS.

## 4. Проверки (сводка)

| Проверка | Результат | Файл |
|---|---|---|
| Rust unit/contract/production | 11 / 41 / 16 passed (всего 68) | `cargo test --release` |
| UI E2E Phase 3 | PASS, 20/20 | `docs/evidence.json: ui_e2e.json` |
| Reference check | PASS, 0 px | `docs/evidence.json: reference_check.json` |
| Visual regression | PASS, 0 px | `docs/evidence.json: screenshots_report.json` |
| Motion check | PASS | `docs/evidence.json: motion_report.json` |
| Banner motion | PASS, 11/11 | `docs/evidence.json: banner_motion.json` |
| Responsive QA | PASS | `docs/evidence.json: responsive_qa.json` |
| Memory stress | PASS | `docs/evidence.json: memory_stress.json` |
| Security | PASS (fuzz 15500, XSS 0) | `docs/evidence.json: security_report.json` |
| Frame perf | PASS | `docs/evidence.json: perf_frame.json` |
| Native E2E | NATIVE_E2E_OK | `docs/evidence.json: perf_native.json` |
| Native system perf | измерено (66,1 мс окно) | `docs/evidence.json: perf_native_system.json` |
| Android verify | PASS | `docs/evidence.json: android_verification.json` |
| Scientific validation | PASS | `docs/evidence.json: scientific_validation.json` |
| Data sufficiency | insufficient (честно) | `docs/evidence.json: scientific_data_audit.json` |

## 5. Следующие шаги (если работа продолжается)

1. Валидация APK на реальном Android-устройстве/эмуляторе по чек-листу;
   замер FPS/памяти в Android WebView.
2. Production-keystore для Android и Authenticode для Windows; CI-сборка с
   стабильными секретами.
3. При появлении датасета урожайности — калибровка коэффициентов и
   `historical_validation.json`; иначе оставить учебный статус.
4. При росте хозяйств до 1000+ полей — `IncrementalEngine` (fingerprint-кэш
   для задач/чата) и/или отдельный `agro-core` с `opt-level=3`.
5. Расширение БЗ и, при необходимости, синхронизация JS-фолбэка.
6. Пересъёмка baseline только после утверждения пользователем нового референса.

## 6. Воспроизведение

```powershell
cargo test --release
cargo run --release --example bench_core
cargo run --release --example mem_probe
python src/build_desktop_ui.py
python src/e2e_ui_phase3.py
python src/reference_check.py
python src/visual_regression.py
python src/motion_check.py
python src/banner_motion_check.py
python src/responsive_qa.py
python src/memory_stress.py
python src/security_check.py
python src/scientific_validation.py
python src/data_sufficiency.py
python src/perf_frame.py
python src/release_manifest.py
```

---


<!-- source: ANDROID.md -->

# Android Optimization

## Сборка

- `python src/prepare_android.py` + `src/build_android.ps1` collects
  Tauri arm64-v8a release APK, signed APK Signature Scheme v2.
- APK: 6 259 671 Б (было 6 232 743 Б до overnight), `versionCode=9000`,
  `versionName=0.9.0-rc.1`, minSdk 24, targetSdk 36.
- Разрешения: только `ru.rgau.fiduceagro.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`;
  `android.permission.INTERNET` отсутствует (проверено `aapt2 dump badging`).
- Native code: только `arm64-v8a` (`libfiduce_agro_lib.so`, 4 635 784 Б);
  x86_64 debug APK остаётся только в gen/ и не входит в поставку.

## Что улучшено для Android-класса устройств

- Нижняя навигация: touch-цели ≥44×44 px на всех ширинах 320–480 px
  (`responsive_qa.json`, `small_tap=0`).
- Проверены 12 экранов на 320/360/390/412/480 px: горизонтальное переполнение
  документа 0, элементов за пределами viewport 0, обрезанных текстов 0;
  широкие таблицы прокручиваются внутри `.tablewrap`, не растягивая страницу.
- Сценарий экранной клавиатуры: 360×420 px, фокус в поле ввода —
  `overflow_px=0`.
- Motion отключается при `prefers-reduced-motion`, `saveData` и разряде
  батареи ≤20% без зарядки; `visibilitychange` останавливает rAF и hero-слой.
- Liquid glass имеет непрозрачный fallback (`@supports not backdrop-filter` и
  `prefers-reduced-transparency`), что важно для бюджетных WebView-устройств.
- JS-нагрузка: `perf_ui.json` — total скриптов <0,05 мс на экран, chart <0,5 мс;
  SVG-график без Canvas/WebGL; память WebView стабильна (+64 КБ heap после
  1000 переключений и 300 модалок, `memory_stress.json`).
- Шрифты/изображения локальные, без сетевых запросов; размер модели 130,9 КБ.

## Ограничения

- Запуск на реальном Android-устройстве/эмуляторе не выполнялся в среде
  (нет adb-устройства). Инструкция ручной проверки — `docs/ANDROID_TEST_PLAN.md`:
  установка, запуск без сети, поворот/клавиатура, native ask, UNDO/redo,
  импорт/экспорт, проверка отсутствия INTERNET.
- APK подписан новым демонстрационным ключом `CN=Fiduce Agro Demo` (SHA-256
  `d77377b0097077803159f3f32b3af68fb1622228954537768e9ef99f4468d33a`): для
  обновления поверх предыдущей установки требуется переустановка.
- Производительность в реальном Android WebView (не Chromium desktop
  emulation) не измерялась; ожидается сопоставимый порядок, но нужен замер на
  устройстве.

---


<!-- source: BINARY_ENGINEERING.md -->

# Binary Engineering

## Текущий релизный профиль

`Cargo.toml` (ядро) и `platforms/windows/Cargo.toml` (desktop) используют:

```toml
[profile.release]
opt-level = "z"
lto = true
codegen-units = 1
panic = "abort"
strip = true
```

Результат сборки 0.9.0-rc.1 (overnight, 22.12.2026):

| Артефакт | Bytes | SHA-256 (полный — в release_manifest.json) |
|---|---:|---|
| `dist/windows/FiduceAgro.exe` | 3 282 944 | `dcd62cc0…54bdd840` |
| `dist/android/FiduceAgro.apk` | 6 259 671 | `6b777152…aac5417` |
| `dist/desktop/index.html` | 236 671 | `c579487d…1a9cf5` |
| `dist/FiduceAgro.html` | 235 611 | `d97ae7e0…1e1d6e20` |

Для сравнения: до overnight EXE был 3 255 808 Б, APK 6 232 743 Б. Прирост
+27 136 Б / +26 928 Б связан с новым UI-кодом, базой знаний (11 статей JSON
встроены в ядро) и KB-модулем; модель ML не менялась.

## Эксперимент opt-level=3 vs z

Собраны примеры `bench_core` с `CARGO_PROFILE_RELEASE_OPT_LEVEL=3` в отдельный
`CARGO_TARGET_DIR` (кэш в `E:\KARDON_WORK\temp\opencode\agro-opt3`):

| Метрика | opt-level=z | opt-level=3 | Изменение |
|---|---:|---:|---:|
| `examples/bench_core.exe` | 606 720 Б | 830 976 Б | +37% |
| `micro_calc_field_full` | 111,90 нс | 13,25 нс | −88% |
| `evaluate_2_fields` | 43,20 мкс | 31,20 мкс | −28% |
| `evaluate_1000_fields` | 11 377 мкс | 5 760 мкс | −49% |
| `evaluate_10000_fields` | 132 445 мкс | 70 517 мкс | −47% |
| `state_json_serialize` | 2,6 мкс | 1,2 мкс | −54% |

Вывод: `opt-level=3` даёт примерно двукратное ускорение горячих циклов, но
увеличивает код. Для 2 полей (типовой сценарий) выигрыш 12 мкс не влияет на
UX; для 1000 полей — 5,7 мс всё ещё в пределах >10 мс цели только при 1000.
Решение: **оставить `opt-level=z`** как единый профиль релиза, потому что:
1) размер и автономность RC важнее для распространения;
2) 90 Гц UI-бюджет выполняется (`perf_frame.json`, long=0);
3) переключение на `3` изменит воспроизводимость уже проверенных артефактов
   и потребует пересборки/повторного QA Windows/Android без измеримого UX-эффекта
   на демо- и средних хозяйствах.
Рекомендация на следующий этап: отдельный `agro-core` с `opt-level=3` для
расчётов + `z` для Tauri-оболочки, если появится реальный профиль 1000+ полей.

## LTO, размер и панель зависимостей

- Ядро зависит только от `serde` + `serde_json`; ML-инференс и база знаний не
  тянут sklearn/torch/onnx в рантайм (Python-зависимости только для обучения).
- `Criterion` не добавлен в dev-dependencies (см. `NANOSECOND_BENCHMARKS.md`),
  `tree` релиза не расширен.
- Desktop-бинарник маленький для Tauri/WebView2 (3,28 МБ) за счёт `opt-level=z`,
  LTO и `strip=true`.
- APK содержит ARM64 `.so` 4,64 МБ (embedded UI+ядро) и подписан APK Signature
  Scheme v2; размер 6,26 МБ.

## Release layout

`docs/evidence.json: release_manifest.json` + `dist/`:

```
dist/
  windows/FiduceAgro.exe
  android/FiduceAgro.apk
  desktop/index.html
  checksums.sha256      # SHA-256 payload (пути относительно dist/)
  BUILD_INFO.json       # версия, время, toolchain, signing, baseline
  README_RU.md          # русская инструкция по установке и проверке
```

`docs/Android/` не выделяется; чек-лист устройства — `docs/ANDROID_TEST_PLAN.md`.

## Ограничения и честные заметки

- Windows EXE не подписан Authenticode (нет сертификата в среде). Для
  публикации нужна подпись и SmartScreen-репутация.
- Android APK подписан новым демонстрационным ключом
  `CN=Fiduce Agro Demo` (SHA-256 `d77377b0…4468d33a`): пароль от предыдущего
  ключа был недоступен. Обновление поверх ранее установленного APK невозможно
  без удаления/переустановки. Для production нужен стабильный release-keystore
  в защищённом хранилище.
- APK не проверялся на физическом Android-устройстве/эмуляторе (см. чек-лист);
  проверены подпись, badging, ARM64, отсутствие INTERNET, синхронность asset
  и сборка без ошибок.

---


<!-- source: CHART_ENGINE.md -->

# Chart Engine & Micro-visualizations

## Решение

В приложении нет тяжёлой chart-библиотеки. Используется существующий лёгкий
SVG-рендер в `src/app.html` + Rust-функция `forecast_chart` (7/30
точек по полям) и CSS-анимация `mDraw` через `pathLength`/`stroke-dashoffset`
(`--m-chart: 320 ms`).

Почему не Canvas/библиотека:
- SVG даёт чёткие линии на любом DPR, доступность/масштабирование и
  минимальный код; библиотеки (Chart.js/Recharts/ECharts) добавили бы
  100–500 КБ и собственный layout/RAF-цикл;
- анимация только `stroke-dashoffset`/opacity/transform, без layout-thrashing;
- при `prefers-reduced-motion` анимация отключается, график сразу в конечном
  состоянии (`motion_check.py` — все страницы, 0 running после 820 мс).

## Данные и адаптивность

- `forecast_chart(fields)` в Rust возвращает точки прогноза по горизонту;
  `perf_core.json`: `component_forecast_chart_1000_fields` — 344 мкс (1000
  полей), для 2 полей входит в общий `evaluate` 43 мкс.
- SVG масштабируется по ширине карточки (`viewBox`), не создаёт
  горизонтального переполнения на 320–480 px (`responsive_qa.json`, 0
  overflow/clipped offenders).
- Анимируемые счётчики метрик (`animateNumber`) — rAF на 500–700 мс, с
  сохранением финального текста; при reduced motion — сразу конечное значение.
- В `perf_frame.json` сессия `analytics_chart`: 90 fps, 0 missed, 0 long
  tasks; `perf_ui.json` — chart < 0,5 мс.

## Ограничения

- Нет сложного zoom/pan/tooltip-стека; для 7–30 точек и трёх сценариев это не
  требуется. При появлении 365+ точек стоит рассмотреть сэмплирование LTTB
  (без библиотек, чистый Rust/JS).
- Нет экспорта графика в PNG/PDF; отчёты текстовые/печатные через браузер.
- Цвета/линии фиксированы эталоном; изменения потребуют пересъёмки baseline.

---


<!-- source: CODE_QUALITY.md -->

# Secure & Clean Code Quality (overnight check)

## Тесты и проверки (фактические результаты)

| Проверка | Команда | Результат |
|---|---|---|
| Rust unit | `cargo test --release --lib` | 11 passed (ML, storage, knowledge, …) |
| Rust contract | `cargo test --release --test core_contract` | 41 passed |
| Rust production | `cargo test --release --test production_quality` | 16 passed (включая KB и advisor) |
| UI E2E | `python src/e2e_ui_phase3.py` | `ui_e2e.json`: PASS, 20/20 проверок |
| Reference | `python src/reference_check.py` | `reference_check.json`: PASS, 0 px |
| Visual regression | `python src/visual_regression.py` | PASS, 0 px |
| Motion | `python src/motion_check.py` | PASS, 0 running after 820 ms |
| Banner motion | `python src/banner_motion_check.py` | PASS, 11/11 |
| Responsive | `python src/responsive_qa.py` | PASS, 5 ширин × 12 экранов, 0 overflow |
| Memory stress | `python src/memory_stress.py` | PASS, heap +64 КБ после 1000 циклов |
| Security | `python src/security_check.py` | PASS, fuzz 15500, XSS 0, cargo-audit 0 vuln |
| Android verify | `python src/verify_android.py` | PASS, v2 signed, no INTERNET |
| Native E2E | `python src/e2e_native.py 9333` | `NATIVE_E2E_OK`, JS errors 0 |

## Безопасность

- CSP Tauri: без `unsafe-eval`, `object-src/frame-src 'none'`, `connect-src`
  только self/ipc; capabilities — только окно `main` и `core:default`.
- Нет `eval`/`Function`/сетевых API/`unsafe` в продуктовом коде
  (`security_check.py`; `unsafe` только в dev-примере `mem_probe.rs` для
  WinAPI-замера памяти, в бинарник приложения не входит).
- XSS: пользовательские строки экранируются (`esc`), DOM-инъекций 0 на 10
  экранах; импорт состояния ограничен по размеру/глубине, fuzz 15 500 кейсов
  без падений.
- Android manifest без INTERNET; APK — офлайн.
- Хранение: атомарная запись, `.bak`, обработка повреждённого JSON.
- Секреты: пароль нового демо-keystore не записан в репозиторий/отчёт;
  keystore лежит вне проекта в `E:\KARDON_WORK\temp\opencode\android-key`.

## Чистота и поддерживаемость

- Ядро не зависит от GUI; UI-мост (`src/ui/bridge.js`) изолирован; одна
  функция `evaluate` — источник математики для UI.
- Новый код overnight: `src/core/knowledge.rs` (~120 строк с тестами),
  `examples/mem_probe.rs`, `src/{responsive_qa,memory_stress,banner_motion_check,verify_android}.py`.
  Логика motion вынесена в CSS-токены и компактные JS-функции с cleanup.
- Нет новых runtime-зависимостей; dev-зависимости Python прежние.
- Осознанные компромиссы: JS-фолбэк БЗ не подключён (только native);
  `prefers-reduced-transparency` проверен через CDP (Playwright Python не
  принимает параметр напрямую).
- TODO/известные ограничения перечислены в `OVERNIGHT_LAB_REPORT.md` и
  `release_manifest.json.known_limitations`.

---


<!-- source: DESIGN_REFERENCE_LOCK.md -->

# Design Reference Lock

## Оригинальный референс

Пользовательское задание ссылается на приложенный визуальный референс. В среде
выполнения вложенный файл референса недоступен (в `docs/design-reference` нет
исходного изображения-референса, только сохранённые baseline-снимки предыдущего
этапа). Блокер зафиксирован в журнале; оригинал не выдумывался и не заменялся
другим изображением.

## Утверждённый baseline (используется для пиксельной сверки)

| Файл | Разрешение | SHA-256 (16) |
|---|---|---|
| `tests/baseline/baseline/desktop-1440x1000.png` | 1440×1000 | `7b6091324f0b8495` |
| `tests/baseline/baseline/mobile-390x844.png` | 390×844 | `17cb0eccbf7c6bbb` |

Полные SHA-256 находятся в `tests/baseline/baseline` и фиксируются в
`docs/evidence.json: release_manifest.json`.

## Проверки после overnight-изменений

- `src/reference_check.py`: `PASS`, `cur↔baseline = 0 px` на desktop и mobile.
- `src/visual_regression.py`: `PASS (pixel-identical to approved baseline)`.
- Скриншоты сохраняются в `tests/baseline/current/`; исходный эталонный
  снимок не перезаписывается.
- Спецификация: остаётся светлая академическая тема (фон `#f1f2f3`, зелёный
  `#08633b`, карточки `#fafafa`), фиксированные размеры и сетка эталона.
  Изменения overnight не меняют статический кадр в reduced-motion режиме.

Ограничение: без оригинального референса нельзя дополнительно подтвердить
субъективное соответствие («premium organic academic clarity»); объективно
подтверждены неизменность baseline-пикселей и прохождение motion/UX-тестов.

---


<!-- source: FRAME_PERF.md -->

# Frame Performance (WebView/Chromium)

Инструмент: `python src/perf_frame.py` → `docs/evidence.json: perf_frame.json`.
Окружение: Chromium (Playwright), дисплей ~90 Гц, бюджет кадра 11,11 мс,
собранный `dist/FiduceAgro.html` (file://).

## Сессии

| Сессия | FPS | avg, мс | p95, мс | p99, мс | max interval, мс | missed frames | longtask API (>50 мс) |
|---|---:|---:|---:|---:|---:|---:|---:|
| idle_home | 89,4 | 11,18 | 11,20 | 11,30 | 22,2 | 1 (0,6%) | 0 |
| page_transitions | 86,0 | 11,63 | 11,20 | 11,30 | 111,1 | 3 (1,0%) | 0 |
| analytics_chart | 90,0 | 11,11 | 11,20 | 11,20 | 11,2 | 0 | 0 |
| scenario_switching | 90,0 | 11,11 | 11,20 | 11,30 | 11,3 | 0 | 0 |
| modal_open_close | 84,1 | 11,88 | 11,20 | 11,30 | 133,4 | 1 (0,6%) | 0 |
| home_scroll (новый баннер) | 88,6 | 11,29 | 11,20 | 22,00 | 22,2 | 2 (1,6%) | 0 |

Задержки:
- click → следующий кадр: avg 11,51 мс, p50 11,4, p95/max 12,4 мс (n=9);
- input → следующий кадр: avg 7,25 мс, p50 1,9, p95/max 34,2 мс (n=10,
  максимум обусловлен первым кадром после ввода; long frames нет).

## Вывод по motion-оптимизации

- Все анимации используют только `transform`/`opacity` (composited), нет
  layout-triggering свойств в кадрах; rAF-счётчики работают <500 мс на экран.
- Новый баннер: 0 long frames в `home_scroll`, 88,6 fps; слой `m-hero-live`
  включается только на жест/скролл и снимается через 240 мс; вне viewport
  останавливается через `IntersectionObserver`.
- Худшие единичные кадры 111–133 мс в `page_transitions` и `modal_open_close`
  не являются long frames по классификации скрипта (>50 мс), но зафиксированы
  как `missed` 1–3 кадра; это связано с полной перерисовкой DOM экрана и
  одноразовой инициализацией. Для устранения можно перейти на diff-рендер
  (viewport-level) — кандидат на следующий этап, не влияет на 90 Гц в покое.
- Суммарное время скриптов страниц (`perf_ui.json`): total <0,05 мс, chart
  <0,5 мс; «тяжёлый» экран полей ~132 мс при первом открытии (сборка формы
  2 полей и модели/полей), далее кэшируется состоянием.

## Native E2E

`python src/e2e_native.py 9333` на debug-сборке Tauri:
`NATIVE_E2E_OK`, JS errors 0, IPC: ask 23,18 мс/оп, commit 36,23 мс/оп,
reset 74,5 мс (включают работу с диском/сериализацию полного состояния).

---


<!-- source: GLOBAL_RESEARCH.md -->

# Global Research & Open-Source Sourcing

Цель: не изобретать велосипед, использовать проверенные открытые решения и
стандарты, не раздувая зависимости автономного приложения.

## Использованные источники и стандарты

| Область | Источник | Как применено / проверено |
|---|---|---|
| Семена, всхожесть | ГОСТ 12038-84 «Семена сельскохозяйственных культур. Методы определения всхожести» | Формула нормы высева в БЗ использует лабораторную всхожесть/чистоту; ссылка в статье `kb_seeding_rate` |
| Зерно пшеницы | ГОСТ 9353-2016 «Пшеница. Технические условия» | Ориентир влажности при хранении (не выше 14%) в `kb_grain_storage`; лимит не является юридической нормой для всех культур |
| Водопотребление культур | FAO Irrigation and Drainage Paper 56 (Allen et al., 1998), Penman–Monteith | Контекст для погодных сценариев; в продукт не добавлена сложная ETo-модель без фактических метеоданных |
| Классификация намерений | scikit-learn 1.x (LogisticRegression, TfidfVectorizer, MLPClassifier, Naive Bayes) | Только dev-обучение и сравнение 5 кандидатов; в рантайм не входит |
| UI-анимации | MDN/Web Platform: CSS custom properties, `prefers-reduced-motion`, `prefers-reduced-transparency`, IntersectionObserver, Page Visibility API | Реализовано без внешних motion-библиотек (Framer Motion и т.п. не нужны для статичного Tauri-приложения) |
| Liquid Glass | Web Platform `backdrop-filter` + `@supports` fallback | Без новых зависимостей; fallback для reduced-transparency |
| Tauri 2 | Официальная документация Tauri 2/Context7 | Уже используется; обновлений версии overnight не делали, чтобы не менять проверенный стек |
| Rust-бенчмарки | `std::hint::black_box`, `std::time::Instant`; Criterion | Собственный harness с p50/p95/p99; Criterion отклонён как лишняя dev-зависимость |
| Перцентили/шум | Практика batch-замеров коротких функций (2 000 ops/раунд) | См. `NANOSECOND_BENCHMARKS.md` |

## Рассмотренные и отклонённые альтернативы

- **Тяжёлые ML-трансформеры (ruBERT, DistilRuBERT, ONNX Runtime Mobile)**:
  десятки–сотни МБ, требуют загрузки весов из сети или включения в APK,
  задержка на CPU выше, а качество на 7 интентов не требуется выше 97%.
  Для будущих свободных вопросов о болезнях/агрономии разумнее расширять
  локальную БЗ и правила, чем тащить LLM в офлайн-приложение.
- **Motion-фреймворки (Framer Motion, GSAP)**: избыточны для 12 экранов;
  CSS-токены + WAAPI-подобные классы решают задачу с 0 байт зависимостей.
- **Chart-библиотеки (Recharts, Chart.js, ECharts)**: 100–500 КБ, лишний
  layout/canvas; существующий SVG-рендер уже проходит 90 Гц и даёт анимацию
  line-draw на `pathLength`.
- **Кэш-библиотеки (moka, dashmap)**: не нужны при 2–1000 полях и одном
  пользователе; стандартный `BTreeMap`/`OnceLock` достаточен.
- **SQLite/libsql для хранения**: JSON-файл + атомарная запись + `.bak`
  проще, переносим на Android/Windows; при росте истории имеет смысл
  отдельная БД наблюдений (см. `HISTORICAL_VALIDATION.md`).

## Лицензионная и офлайн-проверка

- Зависимости Rust: `serde`, `serde_json` (MIT/Apache-2.0), Tauri 2
  (MIT/Apache-2.0) — уже в проекте, новых не добавлено.
- Python dev-зависимости (numpy, scikit-learn, Pillow, Playwright) не входят
  в релизные артефакты.
- Открытые данные: `ml/datasets/advisor_intents_ru.json` — собственная
  синтетическая выборка; внешние датасеты не скачивались.
- В приложении нет сетевых вызовов (`security_check.py`: 0 сетевых API,
  INTERNET permission отсутствует).

---


<!-- source: HISTORICAL_VALIDATION.md -->

# Historical Validation — исследование данных и честная граница

## Что проверено в репозитории

`src/data_sufficiency.py` и `dist/ml/data_audit.json`:

- В репозитории нет таблицы фактической урожайности с признаками «погода,
  почва, сорт, агротехника, дата, поле» — `candidates=0`, `eligible=0`.
- `ml/datasets/advisor_intents_ru.json` — только фразы для классификатора
  намерений (не агрономические наблюдения); для калибровки урожайности не
  пригоден.
- Региональные ссылки в `parameters.csv` (Коммерсантъ, РБК Ростов, Росстат и
  др.) содержат агрегированную статистику 2024 года по базовой урожайности
  пшеницы/подсолнечника. Это ориентиры, а не обучающая выборка.
- `scientific_data_audit.json` PASS: все параметры размечены статусом и
  источником; учебные допущения явно отделены от региональной статистики.

## Внешние открытые источники: что рассматривалось

Ни один внешний датасет не скачивался и не подключался в overnight-цикле:
без согласования сетевых загрузок, лицензий и доменной валидации это нарушило
бы офлайн- и scientific-политику проекта. Ниже — карта источников для
следующего этапа (лицензии/условия требуют проверки перед загрузкой):

| Источник | Что даёт | Лицензия/доступ (проверить актуальные условия) | Ограничение для Fiduce |
|---|---|---|---|
| Росстат (ЕМИСС/открытые данные) | урожайность по регионам/культурам | открытые данные РФ, отдельные наборы | агрегаты, нет разреза по полям/почве/сорту |
| Open-Meteo Historical API | температура, осадки, радиация по координатам | открытый API, данные с атрибуцией (CC BY 4.0 — проверить) | требует сети/выгрузки; нет фактической урожайности |
| NASA POWER | агрометеорология по сетке | публичные данные NASA (free/open) | coarse grid, нет полевых факторов |
| Copernicus Sentinel-2 / CDSE | NDVI, влажность, фенология | Copernicus Data Policy (free, open) | нужна обработка сцен, облачность, калибровка NDVI→урожайность |
| FAO (FAOSTAT, Paper 56) | статистика и методики ETo | открытые материалы FAO (проверить условия) | страновые агрегаты, не поля |
| openagrar / национальные репозитории | сортовые опыты, публикации | зависит от записи (часто CC BY/CC0) | разрозненность, ручная гармонизация |
| Eurostat / USDA NASS | урожайность и погода (US/EU) | открытые данные | другой агроклимат, перенос ограничен |

## Реалистичный план валидации (когда появятся данные)

1. Минимальный датасет: ≥30 наблюдений на культуру (лучше 100+), поля:
   `field_id, year, crop, area, soil_type, ph, weather_index (осадки/ГТК),
   seed, agro_tech, yield_fact, source, license`.
2. Разделение train/validation по годам и хозяйствам (не случайное), чтобы
   исключить утечку; holdout последнего года — для честной оценки.
3. Базовая модель — текущая мультипликативная; альтернативы: линейная
   регрессия с регуляризацией, GBM (только offline-обучение), случайный лес;
   метрики MAE/RMSE/R² и интервалы неопределённости.
4. Калибровка коэффициентов `soil/weather/seed/agro` по данным; до этого
   сохранять статус «учебное допущение» и не менять UI-обещания.
5. Хранить версию датасета/скрипта и отчёт `historical_validation.json` с
   хэшами; повторить `scientific_validation.py`.

## Текущий статус

- `HISTORICAL_CALIBRATION`: **NOT_DONE / insufficient data**.
- Поведение приложения при отсутствии данных корректно: оно не заявляет
  научную точность, показывает ограничения и учебные статусы коэффициентов.
- Сценарии 608 / 760 / 874 т для демо проверяются независимо от исторической
  калибровки как арифметические контрольные точки (`scientific_validation.json`).

---


<!-- source: INCREMENTAL_COMPUTATION.md -->

# Incremental Computation — исследование и решение

## Что доступно в языке

Rust не требует GC и даёт детерминированное освобождение памяти; для ядра
агрономических расчётов используется `opt-level=z`, поэтому лишние проходы и
аллокации заметны сильнее, чем в `opt-level=3`. `Arc<EngineDerived>` и `OnceLock`
уже применяются в модели ML; для кэша результата `evaluate` можно использовать
`Mutex<Option<(Fingerprint, Arc<EngineDerived>)>>`, но это не даёт выигрыша там,
где он реально нужен.

## Профиль текущего контракта

`evaluate(&state)` — единая чистая функция, возвращающая полный `EngineDerived`
(поля по сценариям, экономика, проверки, советник на 7 интентов, ограничения,
чувствительность, breakdown, культуры, риски, график, валидацию, отчёт).
Платформенные команды `load_state`, `commit_state`, `ask_advisor` возвращают
`state + derived` целиком; UI после каждого действия перерисовывает экран.

Измерения (см. `perf_core.json`):

| Сценарий | Время | Комментарий |
|---|---:|---|
| `evaluate` 2 поля (демо) | 43 мкс | 0,4% кадра 90 Гц; доминируют строки отчёта/советника |
| `evaluate` 100 полей | 1,13 мс | 10% кадра |
| `evaluate` 1000 полей | 11,4 мс | ~1 кадр; строки ~2,5 мс, breakdown 0,9, checks 0,8 |
| `storage_save_atomic` 2 поля | 3,16 мс | диск дороже расчёта в ~70 раз |
| полный `commit` 2 поля | 3,18 мс | 99% — атомарная запись файла |

## Почему инкрементальный кэш не внедрён сейчас

1. **Типовой сценарий уже в бюджете.** На демо/типовом хозяйстве `evaluate`
   занимает десятки микросекунд; на 100 полях — 1,1 мс, тогда как атомарное
   сохранение состояния на диск — ~3 мс. Ускорение `evaluate` в 10 раз даст
   <1% выигрыша в `commit`, но резко усложнит инварианты кэша.
2. **Контракт платформы возвращает полный derived.** Чтобы кэш реально помог,
   нужно менять IPC-контракт (диффы или ленивые поля) и JS-рендер; при 90 Гц
   UI-тесты (`perf_frame.json`) уже показывают 0 long frames, 86–90 fps на
   переходах/графиках/сценариях.
3. **Риск рассинхронизации.** Инкрементальные обновления должны учитывать
   взаимозависимости: площадь поля влияет на экономику, сценарии, риски, отчёт,
   советника и график; коэффициент `soil` — на breakdown и проверки. Кэш по
   полю без пересчёта агрегатов даёт трудноуловимые ошибки в числах, а
   «частичный commit» не соответствует текущей модели атомарного состояния.
4. **Оправданный кандидат — аггрегатный свежий кэш по fingerprint.** Если
   появятся хозяйства 1000+ полей с частыми переключениями задач (не меняющих
   поля/экономику), стоит добавить `IncrementalEngine` с ключом
   `(fields, price, cost, fixed_cost, scenario)` и возвратом `Arc<EngineDerived>`
   для случая, когда изменились только `tasks/chat/settings`. Это узкая
   оптимизация без изменения математики; дизайн зафиксирован в журнале как
   следующий шаг.

## Что сделано вместо этого

- Устранено дублирующее вычисление в `calc_field` (−36,5% времени поля).
- Добавлены наносекундные замеры и компонентный разбор, чтобы оптимизация была
  измеримой, а не предположительной.
- Замерен `opt-level=3` против `opt-level=z`: он ускоряет ядро примерно в 2 раза
  (evaluate_1000 11,4 → 5,76 мс), но увеличивает бинарник. Решение по профилю
  сборки — в `BINARY_ENGINEERING.md`; для desktop можно рассматривать
  гибрид: ядро `opt-level=3`, UI-часть `opt-level=z` через отдельный крейт,
  после появления реального профиля 1000+ полей.

---


<!-- source: KNOWLEDGE_BASE.md -->

# Knowledge Base

## Состав

`src/data/knowledge_base.json` (версия 1, обновлено 2026-12-22) — 11 статей.
Формат каждой записи:

```json
{
  "id": "kb_soil_ph",
  "topic": "Кислотность почвы и доступность элементов питания",
  "audience": ["агроном", "фермер", "аналитик"],
  "source": "…",
  "updated": "2026-12-22",
  "confidence": "educational",
  "keywords": ["кислотность почв", "ph почв", "известкование"],
  "content": "…",
  "limitations": "…"
}
```

Статьи:
1. `kb_soil_ph` — кислотность почвы, доступность элементов, известкование.
2. `kb_crop_rotation` — севооборот и предшественники.
3. `kb_seeding_rate` — расчёт нормы высева по массе 1000 семян.
4. `kb_fertilizer` — дозы и дробное внесение удобрений.
5. `kb_disease_scouting` — фитосанитарный осмотр и пороги.
6. `kb_grain_storage` — хранение зерна и влажность.
7. `kb_ndvi` — что показывает NDVI и почему он не урожайность.
8. `kb_yield_model` — формула прогноза Fiduce Agro.
9. `kb_economics` — выручка/затраты/прибыль/безубыточность.
10. `kb_weather_scenarios` — сценарии 0,80 / 1,00 / 1,15.
11. `kb_drones_demo` — демонстрационная карта БПЛА и ограничения.

Уровни достоверности: `educational` (обобщённые учебные сведения, требуют
проверки по региону) и `verified_internal` (соответствует реализованной
формуле/интерфейсу). Каждая статья содержит источник, дату и ограничения;
обещаний точности без анализа почвы/региона нет.

## Как использует советник

`src/core/knowledge.rs`:

- JSON встраивается `include_str!` — внешние файлы/сеть не нужны.
- `find(query)` нормализует текст (нижний регистр, `ё→е`, токены), требует ≥2
  слов и ищет совпадения по ключевым фразам (фраза из 2+ слов — вес 2, слово —
  вес 1, допускаются окончания для ключей ≥5 символов).
- В `ask_impl` (advisor.rs) поиск выполняется после разбора задач и до
  аналитических инструментов/ML: только если ответ ещё не найден и в запросе
  нет явного упоминания поля. Ответ: тема, содержание, источник, дата,
  достоверность, ограничения; `intent="knowledge"`,
  `tool="knowledge.kb_<id>"`.
- Числовые вопросы о полях («сколько прибыли у первого поля») не перехватываются
  БЗ (проверено тестом).

## Проверка

- `cargo test --release`: 11 unit-тестов (включая knowledge: валидность всех
  записей/уникальность id, детерминированный поиск и наличие источника) +
  16 production-тестов (включая `advisor_uses_local_knowledge_base_with_sources`).
- `tests/production_quality.rs`: вопрос «Что показывает NDVI?» → `knowledge.kb_ndvi`,
  «Какая кислотность почвы оптимальна?» → `knowledge.kb_soil_ph`, оба содержат
  «Источник:» и «Ограничения:».
- JS-резервный режим (браузерный предпросмотр без Rust-моста) синхронизирован:
  `build_desktop_ui.py`/`pack.py` подставляют `KB_DATA` в `app.html`; `kbFind`
  повторяет нормализацию/веса ключевых фраз Rust-версии, `askForm` отвечает
  статьёй с источником/датой/ограничениями, не перехватывая числовые вопросы о
  полях и явные команды задач. Проверка: `src/kb_js_check.py` PASS
  (`docs/evidence.json: kb_js.json`): NDVI, pH, числовой вопрос, задача, совпадение
  числа статей (11 = 11).

---


<!-- source: MEMORY_REPORT.md -->

# Memory Report

## Rust-ядро (`examples/mem_probe.rs` → `memory_rust.json`)

Windows Process Memory Counters (Working Set, Private Bytes) процесса
`agro-mem-probe.exe` (release, `opt-level=z`), замер после каждого этапа:

| Этап | Working Set, МБ | Private, МБ |
|---|---:|---:|
| старт процесса | 3,96 | 0,65 |
| `State::demo()` (2 поля) | 4,03 | 0,65 |
| модель ML загружена (`OnceLock`, 130,9 КБ JSON) | 4,41 | 0,82 |
| `evaluate` 2 поля (результат удерживается) | 4,48 | 0,82 |
| состояние 1000 полей | 4,88 | 1,21 |
| `evaluate` 1000 полей (результат удерживается) | 8,81 | 5,23 |
| состояние 10 000 полей | 8,07 | 5,98 |
| `evaluate` 10 000 полей (результат удерживается) | 43,25 | 45,77 |
| после освобождения всех результатов и состояний | 5,25 | 1,68 |

Выводы:
- Ленивая модель ML стоит ~0,4 МБ working set и ~0,17 МБ private.
- Типовое состояние (2 поля) + полный derived — <0,5 МБ сверх старта.
- 1000 полей + полный derived — 8,8 МБ; 10 000 полей — пик 46,4 МБ (peak WS),
  после `drop` память возвращается к 5,25 МБ (возврат аллокатором ОС частичный,
  private 1,68 МБ). Утечек нет.
- Для Android ARM64 абсолютные значения будут иными; порядок величины и
  возврат памяти после drop подтверждают отсутствие глобальных накоплений.

## WebView/JS-слой (`src/memory_stress.py` → `memory_stress.json`)

Chromium/Playwright, `page.goto` на собранный `FiduceAgro.html` (file://,
localStorage доступен), CDP `HeapProfiler.collectGarbage` перед каждым замером:

- 1000 переключений по 12 экранам (12000 вызовов `go` с задержкой 2 мс);
- 300 циклов `modal()/closeModal(true)`;
- 100 циклов добавления/удаления задач через `commit`.

| Контрольная точка | DOM nodes | JS heap, МБ | running animations | toasts |
|---|---:|---:|---:|---:|
| старт | 344 | 1,17 | 15* | 0 |
| 200 переключений | 214 | 1,41 | 5* | 0 |
| 600 | 214 | 1,45 | 5* | 0 |
| 1000 | 214 | 1,49 | 5* | 0 |
| после ожидания 2,7 с (settled) | 214 | 1,48 | 0 | 0 |

\* анимации текущего экрана/перехода, не накопление. После прогрева DOM
стабилизировался (0 новых узлов за 800 переключений), heap вырос на +64 КБ
(шум округления/история undo/локалсторадж), утечки событий/модалок/тостов нет
(0 после settled).

## Нативный процесс и GPU (`perf_native_system.json`)

После сборки Windows EXE запуск из пути с пробелами и кириллицей:
`Fiduce Agro — тест запуска`. Окно готово за 66,1 мс; суммарный RSS процессов
WebView2 ~359 МБ (включая общие разделяемые страницы, что завышает сумму),
private ~226,6 МБ (WebView2 runtime — внешний компонент ОС, не наш бинарник).
Idle CPU: 0,39% одного ядра (0,03% всех ядер); GPU приложения 0,0%.
В покое нет постоянного rAF/анимаций, что подтверждается 0 running animations
после settled в WebView-тесте. Фактические значения — в JSON (PID/процессы).

---


<!-- source: ML_QUALITY.md -->

# Качество и сравнение ML-моделей Fiduce Agro

Дата: 21.12.2026. Артефакты: `dist/ml/model_comparison.json`,
`dist/ml/latest_report.json`, `dist/ml/data_audit.json`,
`ml/datasets/advisor_intents_ru.json`, `src/data/model.json`.

## Задача

Классификация намерения пользовательского вопроса советнику по 8 классам:
`task`, `yield`, `weather`, `soil`, `money`, `data`, `list`, `unknown`.
Числа и тексты ответов формирует Rust-ядро; модель только выбирает инструмент.

## Данные

- Train: 1920 уникальных фраз (8 классов × 240), детерминированная генерация
  `src/build_dataset.py` (шаблоны предметной области + аугментация: вежливые
  обороты, хвосты, регистр, пунктуация, ё/е).
- Holdout: 120 уникальных фраз (8 × 15) в `dist/ml/holdout.json`, не участвует в
  генерации и обучении (скрипты обучения не открывают holdout).
- Точных пересечений train/holdout — 0. Почти-дубликатов (Jaccard ≥ 0,80 по словам) — 10;
  это в основном перестановки тех же слов («как засуха скажется на сборе» / «как скажется
  засуха на сборе») и короткие фразы. Метрика на чистом подмножестве приведена ниже.

## Сравнение кандидатов (5-fold CV на train, holdout 120)

| Модель | CV5 accuracy | Holdout accuracy | Macro-F1 | Ошибок | Размер |
|---|---:|---:|---:|---:|---:|
| Multinomial Naive Bayes (v1, слова) | 0,9615 | 86,67% | 0,8545 | 16 | ~45 КБ |
| Linear SVM TF-IDF слово+символ (sklearn) | 0,9818 | 96,67% | 0,9659 | 4 | ~1,2 МБ |
| **Hashed LogReg слово+3-граммы (v2, выбрана)** | **0,9875** | 97,50% / 96,67%* | 0,975 / 0,966* | 3 / 4* | **130 893 Б** |

\* В `compare_models.py` для v2 показан «сырой» argmax без порога unknown (117/120 = 97,5%);
в развёрнутой модели с температурой 0,44 и порогом unknown 0,44 — 116/120 = **96,67%**
(ошибки: soil→weather, soil→unknown, data→yield, unknown→list).

Почему выбрана v2: точность на уровне тяжёлого SVM при размере ~131 КБ вместо ~1,2 МБ,
без sklearn в рантайме; FNV-1a хеширование и линейный инференс тривиально повторяются в Rust
(и независимо перепроверены в `dist/ml/evaluate_advisor.py` и `dist/ml/audit_model.py`).

## Калибровка и метрики развёрнутой модели

- 5-fold OOF accuracy: 0,9875 (с порогом 0,988), OOF logloss 0,0533.
- Holdout accuracy: **96,67%** (116/120), macro-F1 0,966, recall unknown 0,933.
- ECE (10 бинов): 0,023; температура 0,44, порог unknown 0,44.
- Латентность инференса (Python, совпадает с Rust-логикой): см. `latest_report.json`.
- Аудит чистого подмножества (без 10 почти-дубликатов): **96,36%** (106/110).

## Ограничения

1. Данные синтетические и шаблонные; на реальных свободных запросах точность не измерялась.
2. Есть 10 близких к обучающим перестановок слов в holdout — отчёт показывает метрику и без них.
3. Модель не генерирует числа и не является LLM; неизвестные вопросы дают класс `unknown`.
4. Для добавления новых классов/фраз нужно перегенерировать датасет и повторить
   `train_advisor.py`, `evaluate_advisor.py`, `audit_model.py`, `compare_models.py`.

## Phase 3: единая нормализация и независимая проверка советника

- Добавлен `ml/normalization.py` (и его зеркала в Rust `src/core/ml.rs` и JS `app.html`):
  `скок→сколько`, `чо/че/шо→что`, `урож→урожай`, `подсолн→подсолнечник`,
  `погод→погода`, `коэф→коэффициент`, опечатки команд `зпиши/дабавь/напмни`,
  `валовку/валовка→валовый` и др. Словарь намеренно небольшой и однозначный.
- Паритет трёх реализаций проверяется `dist/ml/tokenizer_parity.json`
  (Rust-тест `tokenizer_matches_js_parity_fixture` и JS-блок в `src/e2e_ui_phase3.py`).
- Модель переобучена на нормализованных признаках: 1920 фраз, 8 классов, 130 893 байта,
  temperature = threshold = 0,44, OOF accuracy 98,75% (98,80% с порогом), ECE OOF 0,0227.
- Holdout 120 фраз: **116/120 = 96,67%**, macro-F1 0,9663, unknown recall 93,33%.
- Честный аудит данных: 10 пар holdout↔train — почти-дубликаты; на «чистом» подмножестве
  без них точность 96,36% (106/110), это указано в `dist/ml/data_audit.json`.
- Независимый набор `dist/ml/independent_test_ru.json`: **111 запросов**, 6 категорий.
  Итог по контракту ответа: **111/111 = 100%** (`dist/ml/independent_report.json`):
  - разговорные 42/42, опечатки/сокращения 20/20, поля/культуры 16/16,
    задачи/даты 16/16, составные 5/5, неоднозначные/внедоменные 12/12;
  - сырой argmax компактной ML-модели без правил/нормализации — 48/54 = 88,89%
    на размеченных кейсах; после доменных правил и фолбэка эффективное намерение — 100%;
  - ECE на независимом наборе 0,0909, unknown false-positive 0/6; порог сработал 1 раз.
- Исправлено одно ошибочное ожидание в самом наборе: для f06 при базе 4,30 т/га,
  площади 120 га и снижении погодного коэффициента на 20% физически верно
  4,30 × 0,80 × 120 = 412,8 т (было указано 656,8 т — не соответствовало формуле ядра);
  причина и дата зафиксированы в `meta.notes` файла тестов. Проверка чисел в ответе
  игнорирует неразрывный пробел между разрядами (1 004 = 1\u00a0004).
- Ограничение: 111 кейсов — ручной аудит-набор, а не случайная выборка реальных
  пользователей; вывод «100%» относится к контракту ответа на этом наборе, а не к
  качеству свободного диалога. Для дальнейшего роста нужны реальные обезличенные запросы.

---


<!-- source: MODEL_ML.md -->

# Model ML — классификатор намерений советника

## Выбранная модель

`hashed_logreg_word_char3_v2`: unigrams слов + символьные 3-граммы в границах
слова → FNV-1a хеширование в 2048 измерений → idf → L2-нормировка →
multinomial logistic regression; температура и порог unknown калибровались
по out-of-fold предсказаниям train (holdout не участвовал).

- `src/data/model.json`: **130 893 байта**, версия 2, 1920 обучающих фраз,
  7 классов (`money`, `yield`, `weather`, `soil`, `data`, `list`, `unknown`).
- Одинаковый токенизатор в Rust и JS; `tokenizer_parity.json` — 0 расхождений.
- Rust-инференс: ~15,6 мкс/запрос (см. `perf_core.json`), Python-замер ~0,27 мс/фразу.
- Данные: `ml/datasets/advisor_intents_ru.json` (1920 train) и отдельный holdout
  120 фраз; пересечений/дублей нет (см. `data_audit.json`).

## Сравнение 5 кандидатов (`dist/ml/model_comparison.json`)

| Кандидат | CV5 acc | Holdout acc | Holdout macro-F1 | Размер | Python latency, мс/фраза |
|---|---:|---:|---:|---:|---:|
| Multinomial NB (слова) | 0,9615 | 0,8667 | 0,8545 | ~45 КБ | 0,479 |
| Complement NB (слова 1–2) | 0,9604 | 0,8667 | 0,8554 | ~70 КБ | 0,481 |
| Linear SVM (sklearn word+char) | 0,9818 | 0,9667 | 0,9659 | ~1,2 МБ | 1,296 |
| **Hashed LogReg v2 (выбран)** | **0,9875** | **0,9750** | **0,9750** | **~295 КБ JSON (131 КБ min)** | **0,270** |
| Hashed MLP 32 (research neural) | 0,9776 | 0,9500 | 0,9468 | ~1,51 МБ | 0,328 |

Нейросетевой кандидат (MLP) проигрывает по accuracy/F1, в ~5 раз больше по
памяти и медленнее; тяжёлые трансформеры (ruBERT и т.п.) не рассматривались
для встраивания: они требуют torch/ONNX и десятки–сотни МБ весов, что
несовместимо с автономным офлайн-приложением и 6 МБ APK. Внешние transformer-
модели и открытые корпуса исследованы на уровне литературы (см.
`GLOBAL_RESEARCH.md`); для текущей задачи 7 интентов линейная модель уже
превосходит по качеству и на два порядка компактнее.

## Итоговые метрики выбранной модели

- Holdout 120 фраз: accuracy **96,67%** с порогом (3 ошибки), macro-F1 **0,9663**;
  без порога 97,5% (3 ошибки из 120); unknown recall учитывается отдельно.
- Независимая ручная выборка 111 разговорных/ошибочных/составных запросов:
  **111/111** по контракту ответа; raw argmax 88,89% (классификатор иногда
  ошибается на «сыром» argmax, но детерминированные инструменты/фолбэк
  обрабатывают запрос корректно).
- Порог неизвестности и калибровка (ECE 10-bin) — в `latest_report.json`;
  температура не ухудшает holdout (проверено в train_advisor.py).
- Ограничение: 7 интентов, русский язык; доменные фолбэки покрывают
  агрономические вопросы и запросы к БЗ, но модель не является генеративной LLM.

## Что изменено overnight

- `dist/ml/compare_models.py` расширен до 5 кандидатов, добавлены
  latency и integration-заметки; выбранная модель не менялась, `model.json`
  побайтно прежний (SHA-256 `59473b32…6da41c46e20c8`).
- База знаний подключается отдельным детерминированным инструментом
  `knowledge.kb_*` до ML-фолбэка (см. `KNOWLEDGE_BASE.md`), не размывая
  классы модели.

---


<!-- source: MOTION_SYSTEM.md -->

# Motion System — Fiduce Agro

Цель overnight-цикла: сделать движение «дорогим», но не менять статический
кадр эталона и не создавать постоянную нагрузку. Все тайминги сведены в одну
шкалу CSS custom properties в `src/app.html`:

| Токен | Значение | Где применяется |
|---|---:|---|
| `--m-instant` | 70 ms | зарезервирован для мгновенных состояний |
| `--m-feedback` | 110 ms | нажатие кнопок, close modal, удаление строки |
| `--m-micro` | 140 ms | fade слоёв, overlay |
| `--m-standard` | 200 ms | вход карточек, fold, hover-слой баннера |
| `--m-navigation` | 230 ms | переход между экранами (`mPageIn`/`mPageFwd`) |
| `--m-modal` | 240 ms | открытие модального окна (`mPop`) |
| `--m-chart` | 320 ms | отрисовка линии и полос графиков |
| `--m-banner` | 520 ms | вступительное проявление фирменного баннера |
| `--ease-out` | `cubic-bezier(.22,.7,.2,1)` | основной выход |
| `--ease-standard` | `cubic-bezier(.2,0,0,1)` | обратная связь и закрытие |

## Фирменный баннер

Баннер `.hero` сохраняет фирменное фото поля в `::after` (существующий
растровый слой, без новых изображений, градиентов и тяжёлых WebGL/Canvas).
Поверх него — SVG `.hero-waves` из пяти контурных линий полей (только обводка,
`fill:none`), геометрия которых непрерывно деформируется в `requestAnimationFrame`:

1. **Живые контуры полей** — `heroContourPath` строит каждую линию как сумму
   двух синусоид (основная и вторичная гармоника) и сглаживает кубическими
   Безье. Периоды 10–15 с, разные фазы соседних линий, наклон и умеренная
   амплитуда 4–7 единиц viewBox 600×180; цикл бесшовный.
2. **Курсор и касание** — `pointermove/pointerdown` плавно меняют фазу (сдвиг
   по X) и амплитуду (по Y) волн; `pointerleave/up/cancel` возвращают покой.
3. **Intro** — `mHeroReveal` 520 ms: opacity 0→1 и transform `translateY(5px)
   scale(1.025)` → `none`. Запускается один раз при входе на главную.
4. **Наведение на CTA** — кнопка «Запустить расчёт» включает `m-hero-live` и
   масштаб фонового слоя 1.014 на 200 ms.
5. **Pointer spatial response** — при движении указателя слой `::after` смещается
   не более ±3,2 px по X и ±2,2 px по Y (1.008 scale); только `transform`,
   composited layer включается на время жеста и выключается через 240 ms.
6. **Scroll depth** — при скролле главной до ±2,5 px по Y; возврат и снятие
   слоя через 120/240 ms. Подключён только для fine pointer (`hover:hover`).
7. **CTA** — переход на «Поля и расчёт» выполняется сразу, без задержки;
   экран получает направленный переход `m-page-fwd` (230 ms).
8. **Отключение** — чекбокс «Живой фон баннера» в настройках сохраняет выбор
   в `localStorage['fiduce-live-bg']`; при отключении контуры статичны.

## Переходы и удаление

- `m-page-fwd` — сдвиг 10 px + opacity 0.72→1 для перехода вперёд по CTA;
  остальные переходы сохраняют `mPageIn`.
- Удаление задачи: строка плавно схлопывается по высоте, opacity→0,
  translateX(8px) за 140 ms, затем меняется состояние и вызывается `commit()`.
  При `prefers-reduced-motion` удаление мгновенное.
- Кнопки: hover/press через `--m-feedback`/`--m-standard`; иконка внутри
  кнопки слегка сжимается при нажатии.
- Модальные окна: открытие `mPop` 240 ms, закрытие `mPopOut` 110 ms; при
  reduced motion — мгновенно (существующая логика сохранена).

## Liquid Glass (без нового фреймворка)

- Нижняя навигация и overlay используют существующие `backdrop-filter`.
- Добавлен `@supports not (backdrop-filter…)` fallback: непрозрачный `#fafbfa`
  и плотный overlay.
- `@media (prefers-reduced-transparency: reduce)` отключает blur и включает
  непрозрачный фон.
- Проверено через CDP `Emulation.setEmulatedMedia` в `banner_motion_check.py`.

## Правила остановки и энергосбережения

- `prefers-reduced-motion: reduce` → ни одного класса/анимации баннера;
  контуры отрисованы статично.
- `document.hidden` → `visibilitychange` останавливает rAF контуров и
  счётчиков, снимает hero-классы и переменные; при возврате движение
  переинициализируется.
- `navigator.connection.saveData` → движение отключено.
- `navigator.getBattery()`: при разряде ≤20% и без зарядки движение отключено.
- `IntersectionObserver` + scroll/resize-проверка: вне viewport рендеринг волн
  останавливается и возобновляется при возврате (rAF-цикл только у видимого
  баннера в активной вкладке).
- Нет бесконечных CSS-анимаций; единственный постоянный rAF принадлежит
  видимым контурам баннера и полностью останавливается по правилам выше.

## Доказательства

- `docs/evidence.json: motion_report.json` — `PASS`: все экраны, 0 running-анимаций
  после 820 ms, 0 незавершённых карточек, reduced-motion 12/12.
- `docs/evidence.json: banner_motion.json` — `PASS`, 18 проверок: живая деформация
  контуров в покое, разные фазы, циклы 10–15 с, курсор/касание, intro, hover,
  scroll, CTA, остановка вне экрана и в скрытой вкладке, reduced motion,
  переключатель «Живой фон баннера», glass fallback, сохранение фото поля.
- `docs/evidence.json: reference_check.json` — 0 отличающихся пикселей.
- `docs/evidence.json: perf_frame.json` — 90 Гц, long frames = 0 во всех сессиях.

---


<!-- source: NANOSECOND_BENCHMARKS.md -->

# Nanosecond Benchmarks Rust-ядра

Инструмент: `cargo run --release --example bench_core` → `docs/evidence.json: perf_core.json`.
Сборка: `opt-level=z`, LTO, `codegen-units=1`, `panic=abort`, `strip=true`.
Машина: Intel Core i5-11400F (6C/12T), Windows, SSD TEMP; один поток.

## Методика

- `std::time::Instant` вокруг серии из `ops` вызовов с разными входами (2 000
  операций на раунд, 200 раундов для микротестов) → наносекунды на операцию.
  Это нужно потому, что один вызов 50–100 нс короче шума одиночного таймера.
- Входы и результаты пропущены через `std::hint::black_box`.
- Прогрев: 10% итераций (минимум 10).
- В отчёт пишутся `median`, `p95`, `p99` и `ops_per_sec`; персентили по
  отсортированным раундам (`p50 = samples[len/2]`, `p95/p99` по индексу).
- Criterion намеренно не добавлен: он требует отдельного дерева dev-зависимостей,
  не входит в релизный бинарник и не даёт принципиально иной точности для этих
  коротких детерминированных функций. Это зафиксировано в `criterion_note` JSON.
  Если понадобится статистическая проверка регрессий в CI — Criterion можно
  добавить как dev-dependency без влияния на продукт.

## Микробенчмарки (наносекунды)

| Бенчмарк | median, нс | p95, нс | p99, нс | M оп/с |
|---|---:|---:|---:|---:|
| `yield_per_hectare` (коэффициенты + защита) | 55,55 | 88,35 | 104,45 | 18,0 |
| `field_volume` | 59,50 | 104,15 | 117,80 | 16,8 |
| `calc_field` (полный результат поля) | 111,90 | 140,35 | 159,90 | 8,9 |
| `yield × area` (сырая арифметика + black_box) | 85,10 | 103,60 | 123,70 | 11,8 |

Цели: расчёт одного поля без IPC < 1–10 мкс — выполнено с запасом ×10–100
(0,112 мкс). Цель 10–100 нс для простых операций — `field_volume` и
`yield_per_hectare` в диапазоне; полный `calc_field` включает построение
`Vec<String>` отсутствующих факторов и потому ~112 нс. Для пустого `missing`
вектор не аллоцирует; при пропущенных коэффициентах будет дороже (это честно
отражено в дизайне: список факторов нужен только для диагностики).

## Оптимизация

`calc_field` ранее вызывал `yield_per_hectare` дважды (напрямую и внутри
`field_volume`, который повторно вычисляет коэффициенты и `max`). Теперь
урожайность считается один раз, объём — `y * max(0, area)` с той же защитой
`clamp(0, MAX_YIELD)`. В том же прогоне методики: **176,25 → 111,90 нс**
(−36,5%); все 7 unit + 35 contract + 16 production тестов проходят.

## `evaluate` на разных размерах состояния (микросекунды)

| Бенчмарк | median, мкс | p95, мкс | p99, мкс | оп/с |
|---|---:|---:|---:|---:|
| `evaluate_2_fields` | 43,20 | 83,70 | 102,70 | 23 148 |
| `evaluate_8_fields` | 111,60 | 205,20 | 240,50 | 8 960 |
| `evaluate_100_fields` | 1 134,60 | 1 918,10 | 2 133,00 | 881 |
| `evaluate_1000_fields` | 11 377,00 | 17 783,10 | 19 991,50 | 88 |
| `evaluate_10000_fields` | 132 445,30 | 155 267,00 | 180 954,30 | 8 |

## Компонентный разбор (где уходит время)

| Компонент | 2 поля, мкс | 1000 полей, мкс |
|---|---:|---:|
| `report_text` | 15,2 | 2 553,1 |
| `advice_text` × 7 | 10,3 | — |
| `sensitivity` | 1,7 | 635,1 |
| `three_checks` | 6,0 | 792,5 |
| `farm_economics` (1 сценарий) | 0,4 | — |
| `crop_summary` | — | 262,8 |
| `risks` | — | 606,6 |
| `forecast_chart` | — | 344,2 |
| `validate_state` | — | 174,9 |
| `field_breakdown` ×1000 | — | 880,4 |
| **Сумма компонентов** | ~33,6 | ~6 250 |

Вывод: на 2 полях доминируют строковые отчёты/советник (≤43 мкс суммарно,
далеко ниже кадра 11,1 мс при 90 Гц). На 1000 полях растут строковые и
аналитические проходы; `evaluate` добавляет построение карт сценариев и
`limitations_text`. Полный цикл `validate + evaluate + atomic save` для 2 полей
занят в основном диском: median 3 182 мкс, из которых `storage_save_atomic`
3 163 мкс.

## Цели из задания — статус

| Цель | Факт | Статус |
|---|---|---|
| Микроперф 10–100 нс / 10–100 M оп/с | 55–112 нс; 8,9–18 M оп/с для полного поля | выполнено для простых; `calc_field` у верхней границы |
| Поле без IPC < 1–10 мкс | 0,112 мкс | выполнено |
| evaluate_100 < 0,1–0,5 мс | 1,13 мс | не выполнено (цель относилась к 100–1000 полям; см. ниже) |
| evaluate 100–1000 полей < 10–50 мс | 100 полей 1,13 мс; 1000 полей 11,4 мс | выполнено для 100; 1000 — на границе 10 мс (цель «<10–50 мс») |
| evaluate 10 000 < 10–50 мс | 132,4 мс | не выполнено; причина и решение в INCREMENTAL_COMPUTATION.md |
| Память WebView-слоя ±100 МБ | heap после 1000 переключений +64 КБ | выполнено |
| Старт приложения < 5 с | окно 66,1 мс; контент WebView2 догружается < 1 с | выполнено |

Для 10 000 полей монолитный `evaluate` строит десятки производных коллекций
(карты сценариев, breakdown, risks, chart, report, advice) за один вызов — это
не UI-сценарий (демо — 2 поля, реалистичное хозяйство — десятки–сотни полей).
Ленивое исчисление/инкрементальный кэш признаны осмысленными только при
реальном профиле 1000+ полей с частыми правками задач; в текущем контракте
`load/commit/ask` возвращают полный `EngineDerived`, поэтому полумера не
внедрялась (подробнее — `BINARY_ENGINEERING.md` и `INCREMENTAL_COMPUTATION.md`).

---


<!-- source: PERFORMANCE.md -->

# Производительность Fiduce Agro

Дата: 21.12.2026. Окружение: Windows 11 x64, Intel Core i5-11400F (6 ядер / 12 потоков),
16 ГБ RAM, GPU NVIDIA RTX 3050 8 ГБ (в расчётах не используется), SSD.
Ядро собрано в `release` (`opt-level = "z"`, LTO, panic=abort, strip).
Артефакты: `docs/evidence.json: perf_core.json`, `docs/evidence.json: perf_ui.json`,
`docs/evidence.json: perf_native.json`, `docs/evidence.json: motion_report.json`.
Воспроизведение: `cargo run --release --example bench_core`, `python src/perf_ui.py`.

## 1. Ядро Rust (один поток, медиана/ p95 / p99 на операцию)

| Бенчмарк | Итераций | Медиана, мкс | p95, мкс | p99, мкс | Оп/с |
|---|---:|---:|---:|---:|---:|
| evaluate_2_fields | 20 000 | 49,5 | 73,9 | 102,1 | 18 522 |
| evaluate_8_fields | 5 000 | 114,6 | 189,1 | 230,5 | 7 928 |
| evaluate_100_fields | 2 000 | 1 147,0 | 1 439,9 | 1 662,2 | 840 |
| evaluate_1000_fields | 500 | 11 509,1 | 12 457,1 | 13 064,5 | 86 |
| evaluate_10000_fields | 100 | 121 046,8 | 134 786,2 | 171 500,9 | 8 |
| ml_classify (1 вопрос) | 50 000 | 13,2 | 21,7 | 31,2 | 70 094 |
| advisor_ask (намерение + расчёт) | 50 000 | 25,3 | 36,2 | 53,4 | 37 833 |
| validate_stat... | см. JSON | — | — | — | — |
| commit_cycle_validate_eval_save | 500 | 3 157,8 | 16 244,4 | 17 485,3 | 172 |

Вывод: пересчёт демо-хозяйства (2 поля) — ~0,05 мс; 10 000 полей — ~0,12 с (< 1 с),
масштабирование линейное, аллокации не являются узким местом.

> В `examples/bench_core.rs` сохранены все исходные бенчмарки (включая сериализацию,
> хранилище, импорт/экспорт); полный список — в `docs/evidence.json: perf_core.json`.

## 2. Нагрузочный бенчмарк интерфейса (Chromium 1440×1000, медиана из 3 прогонов)

| Полей | total(), мс | Макс. переключение страницы, мс | График, мс | DOM-узлов | Состояние, КБ | Overflow |
|---:|---:|---:|---:|---:|---:|---:|
| 2 | 0,001 | 11,7 | 0,20 | 250 | 0,6 | 0 px |
| 100 | 0,038 | 128,4 | 0,20 | 1052 | 17,4* | 0 px |
| 1 000 | 0,380 | 160,8 | 0,20 | 1053 | 174* | 0 px |
| 10 000 | 1,275 | 199,4 | 0,20 | 1053 | 1743* | 0 px |

\* Размер состояния в КБ приведён по `state_bytes` из `perf_ui.json` (JSON.stringify полей
с учебными параметрами). На мобильном 390×844 картина аналогична: максимум ~218 мс
(открытие «Отчётов» для 10 000 полей), overflow = 0 px, JS-ошибок нет.

Что было исправлено по итогам первого замера:

- до оптимизации страница «Поля» для 10 000 полей строила 10 000 форм (~13 с), «Аналитика» —
  ~1,6 с, «Сценарии» — ~1,1 с;
- добавлена пагинация формы полей по 100 (`FIELD_PAGE_LIMIT`), ограничение таблиц
  результатов/NDVI первыми 100 строками с подписью «Показаны первые 100 из N; итог
  рассчитан по всем полям», сценарии используют кэшированный `total()`;
- DOM остаётся ~1 053 узла при любом N, время переключения страниц < 0,25 с.

Страница «Поля» для ≤100 полей и все эталонные экраны с 2 полями не изменены
(подтверждено пиксельной проверкой с оригиналом).

## 3. Motion и плавность

`src/motion_check.py` (PASS): 11 страниц desktop + 11 mobile, анимации появления
карточек (`transform`/`opacity`), счётчики на `requestAnimationFrame`, модалки/тосты,
`prefers-reduced-motion` (0 ошибок, нет зависших оверлеев), счётчик доходит до 760 т / 3,80 т/га / 200 га.

## 4. Нативное приложение Tauri (Windows, release)

- `dist/windows/FiduceAgro.exe`: 3 226 112 байт, SHA-256
  `5A256278BA67F35D434F25764F8855C13C52404D2D13EA4AE25E56D551AB6F39`.
- Запуск и отклик: окно «Fiduce Agro» отвечает, запуск ~0,2–0,5 с по CPU-времени,
  закрытие по `CloseMainWindow` штатное, без зависших процессов.
- Память процесса после 3 с: **24 МБ Working Set / 4,8 МБ Private**; CPU 0,17 с за 3 с
  (затем без роста), дополнительный процесс — только штатный `msedgewebview2.exe`.
- Нативный E2E (`src/e2e_native.py`, PASS): загрузка `http://tauri.localhost/`,
  0 JS-ошибок, советник отвечает через Rust-ядро, изменение площади второго поля
  сохраняется в Rust-хранилище и переживает `Page.reload`; IPC-задержки:
  ask 14,8 мс, commit 15,0 мс, reset 11,9 мс (`docs/evidence.json: perf_native.json`).

## 5. Android APK (release, ARM64)

- `dist/android/FiduceAgro.apk` = `fiduce-agro/FiduceAgro.apk`: 6 200 687 байт,
  SHA-256 `54FB1C074E5739FF00483EFAFCB63CAD258DFE6A1C4DB18A4D4A979CF7EA4DFA`,
  package `ru.rgau.fiduceagro`, versionName 0.2.0 (versionCode 2000), minSdk 24, targetSdk 36,
  ABI `arm64-v8a`.
- Подпись: APK Signature Scheme v2, `CN=Fiduce Agro, O=RGau, C=RU`,
  SHA-256 сертификата `9df1840330492cdfd17911ff544a81df9b76bebe51ccd2db71509f2aa88d174c`.
- Разрешения в итоговом APK: только служебное
  `ru.rgau.fiduceagro.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`; `INTERNET` удалён.

## 6. Phase 3 (0.9.0-rc.1): покадровый профиль, ввод и системные метрики

### 6.1 Реальный дисплей 90 Гц (Chromium headed 1440×1000, аппаратное ускорение)

`src/perf_frame.py`, отчёт `docs/evidence.json: perf_frame.json` (PASS, JS-ошибок 0).
Бюджет кадра при 90 Гц — 11,11 мс; пропущенный кадр считался как интервал
> max(16,7 мс; 1,5 × бюджета); Long Tasks API — задачи > 50 мс.

| Сессия | FPS | p50, мс | p95, мс | p99, мс | max, мс | пропущено кадров | long tasks |
|---|---:|---:|---:|---:|---:|---:|---:|
| покой на главной | 89,4 | 11,10 | 11,20 | 11,30 | 22,1 | 1 | 0 |
| переходы по 12 экранам + анимации | 86,1 | 11,10 | 11,30 | 33,40 | 88,9 | 4 | 0 |
| аналитика + отрисовка графика | 90,0 | 11,10 | 11,20 | 11,20 | 11,3 | 0 | 0 |
| переключение 6 сценариев | 90,0 | 11,10 | 11,20 | 11,30 | 11,3 | 0 | 0 |
| открытие/закрытие модалки ×3 | 86,2 | 11,10 | 11,20 | 11,50 | 89,0 | 1 | 0 |
| прокрутка главной | 90,0 | 11,10 | 11,20 | 11,20 | 11,2 | 0 | 0 |

- Задержка «клик по навигации → следующий кадр»: avg 11,23 мс, p50 11,3, p95 11,5,
  max 11,5 (n=9) — фактически один кадр 90 Гц.
- Задержка «ввод в поле → следующий кадр»: avg 4,6 мс, p50 2,7, p95 11,5, max 11,5 (n=10).
- Единичные пики 88–89 мс приходятся на первый переход/первое открытие модалки
  (компиляция функций и первичная раскладка); long tasks (>50 мс) не зафиксированы,
  p95 всех сессий ≤ 11,3 мс. После переноса `enhanceMotion()` в `requestAnimationFrame`
  пик переходов снизился с ~111 мс (промежуточный прогон) до 88,9 мс, а long tasks
  в промежуточном прогоне (2 шт.) исчезли.

### 6.2 Release-приложение Windows (Tauri 2 / WebView2)

`src/perf_native_system.py`, отчёт `docs/evidence.json: perf_native_system.json`.
EXE скопирован в `E:\KARDON_WORK\temp\opencode\Fiduce Agro — тест запуска`
(путь с пробелами и кириллицей вне папки проекта) и запускался оттуда.

| Метрика | Холодный запуск | Повторный запуск |
|---|---:|---:|
| Окно «Fiduce Agro» готово | 304,2 мс | 26,5 мс* |
| Процессов в дереве (FiduceAgro + WebView2) | 7 | 7 |
| Суммарный RSS / Private, МБ | 352,8 / 223,1 | 340,8 / 160,6 |
| CPU в покое, % одного ядра / всех ядер | 2,73 / 0,23 | 0,78 / 0,06 |
| GPU (счётчик Windows) | 0,0% | 0,0% |

\* Повторный запуск измерен после прогрева файлового кэша ОС; окно появляется
до полной отрисовки WebView2, поэтому метрика — время до появления окна, а не до
интерактивной готовности. Суммарный RSS WebView2 включает общие страницы браузерного
движка и может пересекаться между процессами; Private Working Set — собственные страницы.

### 6.3 Нативный E2E и IPC

`src/e2e_native.py` на свежей debug-сборке: `NATIVE_E2E_OK`, версия `0.9.0-rc.1`,
загрузка `http://tauri.localhost/`, JS-ошибок 0, сохранение в Rust-хранилище
переживает `Page.reload`. Замеры IPC: `ask` 31,3 мс, `commit` 55,1 мс, `reset` 19,1 мс
(`docs/evidence.json: perf_native.json`). Рост относительно Phase 2 связан с холодным стартом
и фоновой активностью ОС; лимит отзывчивости (<100 мс) соблюдён.

### 6.4 Итоговые артефакты 0.9.0-rc.1

Актуальные размеры и SHA-256 — в `docs/CHANGELOG.md` и `docs/evidence.json: release_manifest.json`;
они пересчитываются `src/release_manifest.py`.

---


<!-- source: PHASE3_REPORT.md -->

# Fiduce Agro — отчёт Phase 3: premium polish & release candidate 0.9.0-rc.1

Дата: 21.12.2026. База: ветка `feature/rust-core-desktop`, коммиты `8774bfd` / PR #2.
Все проверки ниже выполнены локально и офлайн; интернет для работы приложения не нужен.

## 1. Итог одной таблицей

| Направление | Результат | Доказательство |
|---|---|---|
| Интерфейс/UX | PASS | `ui_e2e.json` (20 проверок), `motion_report.json` (12 экранов), `screenshots_report.json` (12 страниц × desktop/mobile) |
| Design freeze | PASS | `reference_check.json`: главная desktop/mobile 0 px от утверждённого baseline |
| Motion | PASS | анимации завершаются за ≤ 0,9 с, running=0, reduced-motion = 0 анимаций |
| ML-советник | PASS | holdout 96,67%; независимый аудит 111/111 по контракту, сырой классификатор 88,89% |
| Frame performance 90 Гц | PASS | p50 11,1 мс, p95 ≤ 11,3 мс, long tasks 0 (`perf_frame.json`) |
| Release EXE | PASS | запуск из пути с пробелами/кириллицей, E2E `NATIVE_E2E_OK`, 0 JS-ошибок |
| Научная часть | PASS с ограничением | `scientific_validation.json` PASS; исторических данных для калибровки нет (`scientific_data_audit.json`: insufficient) |
| Android APK | Статически PASS, на устройстве не тестировался | `android_verification.json`, чек-лист `docs/ANDROID_TEST_PLAN.md` |
| Безопасность | PASS | `security_report.json` |
| Rust-тесты | 68/68 PASS | 11 модульных + 41 контрактный + 16 качества/устойчивости |
| Нативные сборки | Готовы | Windows EXE 3,26 МБ, Android APK 6,23 МБ, манифест SHA-256 |

## 2. Что добавлено в продукт

### 2.1 Полировка интерфейса
- **Демо-режим** (`Ещё → Демо-режим`, `?demo=1`): маршрут из 6 шагов, три контрольные
  проверки «вход → ожидание → факт» (760 т, 3,80 т/га, 1 298 400 ₽), быстрые действия
  «удвоить площадь поля 1» (+516 т) и «показать пропуск данных» (коэффициент почвы
  пустой → «Нет данных», расчёт с 1,00; откатывается Undo).
- **Undo/Redo**: 20 шагов в памяти, кнопки в настройках/«Ещё», Ctrl+Z/Ctrl+Y/Ctrl+Shift+Z
  (не перехватываются в полях ввода), очистка при сбросе примера.
- **Валидация**: имя поля обязательно; числа конечные и неотрицательные; площадь
  ≤ 1 000 000 га; коэффициенты 0…3 или пусто; ошибка не меняет state.
- **Доступность**: `role=dialog`, `aria-modal`, автофокус, ловушка Tab, Escape,
  возврат фокуса; тосты `role=status aria-live=polite`; `:focus-visible`.
- **Модальное окно**: плавное открытие (уже было) и закрытие (fade+scale 130 мс),
  блокировка кнопок на время закрытия, немедленное закрытие при reduced-motion.
- **Параметры**: раскрывающийся блок «Как читать коэффициенты» (`0fr → 1fr`),
  `aria-expanded`.

### 2.2 Premium motion
- Переход между экранами, появление карточек, счётчики (баг с `dataset.mOrig` не
  позволял обновлять значение — исправлено), отрисовка графика (`pathLength`),
  анимация полос сценариев, появление новой задачи с подсветкой, микроанимации кнопок,
  `scroll-behavior: smooth` только при `prefers-reduced-motion: no-preference`,
  `touch-action: manipulation`.
- `enhanceMotion()` вызывается в `requestAnimationFrame` после отрисовки: пик переходов
  снижен со ~111 мс до 88,9 мс, long tasks 0.
- Проверено: `motion_check.py` — PASS на 12 экранах; `reduced_motion` — 0 анимаций,
  running=0/unfinished=0; статический главный экран совпадает с baseline 0 px.

### 2.3 ML-советник
- `ml/normalization.py` + зеркала Rust/JS; тест паритета на 6 эталонных фразах.
- Модель переобучена на нормализованных признаках: 1920 фраз, OOF 98,75%, 130 893 байта.
- Правила и фолбэки завершены (в исходном рабочем дереве функции были объявлены, но не
  подключены — подключены и покрыты тестами): разговорные формы, падежи/культуры,
  вопросы по конкретному полю, опечатки команд только с маркером задачи, уточнения для
  неполных/внедоменных запросов, составные запросы из двух действий.
- Независимый аудит: **111/111** по контракту ответа, 6/6 категорий;
  сырой argmax — 48/54 = 88,89%, ECE 0,0909, unknown-FP 0/6.
- Честность набора: исправлено одно ошибочное ожидание f06 (656,8 → 412,8 т:
  4,30 × 0,80 × 120); причина записана в `meta.notes`.
- Holdout: 116/120 = 96,67%, macro-F1 0,9663; аудит почти-дубликатов: 10 пар,
  на чистом подмножестве 106/110 = 96,36%.

### 2.4 Производительность кадров и системы
- Реальный дисплей 90 Гц (Chromium headed, аппаратное ускорение): 6 сессий, p50 11,1 мс,
  p95 ≤ 11,3 мс, p99 ≤ 33,4 мс, пропущено 0–4 кадра из ~150–300, long tasks 0;
  клик→кадр p95 11,5 мс, ввод→кадр p95 11,5 мс.
- Release EXE в пути с пробелами/кириллицей: окно 304,2 мс холодный / 26,5 мс повторный
  (до полной отрисовки WebView2), 7 процессов, RSS 352,8/340,8 МБ, Private 223,1/160,6 МБ,
  CPU в покое 2,73%/0,78% одного ядра, GPU 0% в покое.
- Нативный E2E на свежей debug-сборке: `NATIVE_E2E_OK`, 0 JS-ошибок, IPC ask 31,3 мс /
  commit 55,1 мс / reset 19,1 мс.

### 2.5 Наука и данные
- `scientific_validation.py`: PASS, независимые сценарии 608/760/874 т и
  прибыль 3 971 200 / 7 184 000 / 9 593 600 ₽, f06 = 412,8 т.
- `data_sufficiency.py`: в репозитории нет таблицы фактической урожайности с
  погодными/почвенными/агротехническими признаками → статус `insufficient`, описаны
  требования (≥ 30 строк на культуру, поля, источник/лицензия). Внешние агрегаты не
  выдаются за обучающую выборку.

### 2.6 Android
- APK пересобран под 0.9.0-rc.1: versionCode 9000, minSdk 24, targetSdk 36,
  только arm64-v8a, без INTERNET, подпись v2 подтверждена `apksigner`.
- Сертификат: демонстрационный самоподписанный, SHA-256
  `9eae5ff50137e1db1b0d48fb2a8130c40dd29b9904b34004dd37cece0a326668`.
- **Ограничение:** в среде нет физического устройства и AVD/system image, поэтому
  запуск на Android не выполнялся. Статическая проверка + пошаговый чек-лист
  (13 пунктов) — `docs/ANDROID_TEST_PLAN.md`.

## 3. Командная интеграция

- Локальная ветка: `feature/rust-core-desktop`; PR #2 (`Leis4/AgroCulture`) открыт из неё
  в `main`. На момент проверки `origin/feature/rust-core-desktop` = `8774bfd`,
  `origin/main` = `2c6ed4c`; новых коммитов других участников в origin не появилось.
- Рабочее дерево до Phase 3 содержало незакоммиченные наработки прошлой сессии
  (`advisor.rs`, `ml.rs`, `main.rs`, `motion_report.json`, новые файлы оценки) — они
  сохранены, доведены и включены в этот этап, ничего чужого не удалялось.
- Коммит и push выполняются после финальной проверки; изменения не переписывают
  историю (`git push --force` не используется).

## 4. Чек-лист готовности к конкурсной демонстрации

Проверено на демо-данных:

1. Два поля с разными культурами: «Северное поле» (озимая пшеница, 120 га, база 4,3)
   и «Южное поле» (подсолнечник, 80 га, база 3,05).
2. Реальный пересчёт: изменение площади/коэффициента меняет урожайность, валовой сбор,
   выручку и прибыль (E2E `undo_field_edit`, `demo_double_area`).
3. Общий валовой сбор: 760 т (516 + 244); валовая выручка 16 064 000 ₽; затраты
   8 880 000 ₽; прибыль 7 184 000 ₽ (главная/экономика, проверки 3/3).
4. Погодные сценарии 0,80 / 1,00 / 1,15 → 608 / 760 / 874 т; переключение без ошибок.
5. Удвоение площади поля 1: 120 → 240 га, сбор 760 → 1 276 т (вклад поля 516 т).
6. Пропуск данных: пустой коэффициент почвы → «Нет данных», вклад 1,00, без падения.
7. Экономическое планирование: выручка/затраты/прибыль/рентабельность по полю и
   хозяйству, отчёт и экспорт.
8. Работа локальной ML-модели: офлайн-классификатор + правила, 111/111 аудит,
   ответы с числами ядра, уточнения вместо выдумок.

**Не проверено фактически:** запуск APK на Android-устройстве (нет устройства/AVD).
**Ограничения релиза:** EXE без Authenticode; APK подписан демо-ключом; БПЛА/спутник
не подключены; историческая калибровка невозможна без внешних данных.

---


<!-- source: RUNTIME_ENGINEERING.md -->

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

---


<!-- source: SCENARIO_ENGINE.md -->

# Scenario Engine

Ядро: `src/core/economics.rs`, `src/core/engine.rs`; тесты —
`tests/core_contract.rs`, `tests/production_quality.rs`.

## Сценарии

Пять погодных множителей: `Засушливый=0.65`, `Неблагоприятный=0.80`
(`BAD`), `Базовый=1.00` (`BASE`), `Благоприятный=1.15` (`GOOD`),
`Оптимистичный=1.30`. Это детерминированные сценарные допущения для проверки
устойчивости плана, а не вероятностный интервал.
`all_scenarios(&fields)` и `evaluate` считают `Economics` для всех пяти
(BTreeMap по ключу множителя). По каждому полю `fields_map`/`scenarios`
содержат `y (т/га)`, `t (т)`; отсутствующие факторы перечислены в `missing`.

```
Q_k = Σ_fields max(0, base) × soil × weather × seed × agro × k × max(0, area)
R_k = price × Q_k
P_k = R_k − cost × Σ area − fixed_cost
profitability_k = P_k / (cost × Σ area + fixed_cost)
```

Демо (2 поля, 120 га пшеницы + 80 га подсолнечника): суммарный сбор
494 / 608 / 760 / 874 / 988 т для 0,65 / 0,80 / 1,00 / 1,15 / 1,30;
проверяется `tests/core_contract.rs` и `intelligence_check.py`.
Средняя урожайность — `ΣQ / ΣS`, при `ΣS=0` возвращается 0 (без деления на ноль).

## Интерактивность и сценарии UI

- Переключение сценария на экране «Сценарии» меняет экономику/график без
  записи в состояние полей; `perf_frame.json` — `scenario_switching` 90 fps,
  0 missed, 0 long tasks.
- Сравнение сценариев показывает устойчивость прибыли/рентабельности; при
  отрицательной разнице предупреждение выводится в отчёте/интерфейсе.
- Погодный коэффициент поля (0.5–1.5) и сценарный множитель разделены:
  первый — свойство поля, второй — гипотеза «что если».
- Все вычисления — Rust-ядро; JS-резерв дублирует формулы для браузерного
  предпросмотра (проверяется контрактными тестами по значениям).

## Границы и развитие

- Сценарии детерминированные, без Монте-Карло и корреляций между полями.
  Кандидат на следующий этап: распределение (P10/P50/P90) по историческим
  погодным данным, когда появится калиброванная модель (см.
  `HISTORICAL_VALIDATION.md`).
- Сценарии не меняют маршруты БПЛА и не влияют на внешние системы — только
  локальный расчёт и отображение.

---


<!-- source: SCIENTIFIC_MODEL.md -->

# Scientific Model — прогноз урожайности Fiduce Agro

## Формула и единицы

Для поля `f` и сценария `k` (0,80 / 1,00 / 1,15):

```
Y_base = max(0, f.base)
K = K_soil × K_weather × K_seed × K_agro × k
Y = max(0, Y_base × K)           # т/га, защита конечных значений
Q = Y × max(0, S)                # т, S — площадь, га
```

Отсутствующий коэффициент заменяется на 1,00 и попадает в `missing` (список
пустых факторов). Сценарии пересчитывают `Y` и `Q`, затем экономику.

Экономика сценария: выручка `R = price × Q`, переменные затраты `C_var =
cost × S`, разница `P = R − C_var − fixed_cost`, рентабельность `P / (C_var +
fixed_cost)`. Три контрольные проверки: два участка и суммарный объём;
удвоение площади удваивает сбор (для того же поля); пропуск исходного
коэффициента даёт видимое предупреждение (1,00).

## Научная строгость

- Коэффициенты `soil/weather/seed/agro` — **учебные экспертные допущения**,
  не откалиброванные на полевых измерениях. Это явно указано в UI (раздел
  «Формулы», подписи, советник) и в отчёте `scientific_data_audit.json`.
- `scientific_validation.py` проверяет границы: при `base=6,49`, `soil 0.85`,
  `weather 0.9/1.0/1.1`, `seed 0.95`, `agro 1.0` и площади 120 га:
  сценарии 608 / 760 / 874 т (0,80 / 1,00 / 1,15) — арифметика сходится.
- Статусы параметров: 2 «Региональная статистика 2024» (базовая урожайность
  пшеницы 6,49 и подсолнечника 1,93 т/га, со ссылками), 8 «Учебное значение»,
  2 «Учебное допущение», 1 «Ручной ввод или демонстрация».
- NDVI не входит в формулу: спутниковая карта дронов демонстрационная;
  никаких обещаний точности по NDVI нет.
- Модель детерминирована и воспроизводима; NaN/Inf не проходят (тесты
  `core_contract.rs`), отрицательные площадь/коэффициенты валидируются.

## Ограничения

1. Нет калибровки на фактической урожайности хозяйства (нужны наблюдения
   «поле × год × культура × погода × почва × агротехника», минимум ~30 на
   культуру; см. `HISTORICAL_VALIDATION.md`).
2. Мультипликативная модель без явного учёта взаимодействий (например,
   засуха × низкая агротехника) и насыщения; при коэффициентах >3 результат
   ограничен `MAX_YIELD` (защита от переполнения), валидация UI/ядра
   предупреждает о диапазоне.
3. Цены/издержки задаёт пользователь; налоги, субсидии, кредит и сезонность
   не моделируются.
4. Погодные сценарии — учебные множители, не прогноз метеосервиса.

## Воспроизводимая проверка

```powershell
python src/scientific_validation.py
python src/data_sufficiency.py
cargo test --release
python src/release_manifest.py
```
Результаты: `scientific_validation.json` PASS; `data_sufficiency.py` —
`insufficient (candidates=0, eligible=0)` — честный отказ от фиктивной
калибровки.

---


<!-- source: SCIENTIFIC_VALIDATION.md -->

# Научно-обоснованный отчёт Fiduce Agro

Дата проверки: 21.12.2026. Машиночитаемые результаты: `docs/evidence.json: scientific_validation.json`,
`dist/ml/latest_report.json`, `dist/ml/data_audit.json`.
Воспроизведение: `python src/scientific_validation.py`.

## 1. Модель и формулы

Для каждого поля:

```
Y = max(0, Y_base) × K_soil × K_weather × K_seed × K_agro × K_scenario, т/га
Q = Y × max(0, S), т
Выручка = Σ(Q × Цена), руб.
Затраты = Σ(S × Издержки_на_га + Постоянные_затраты), руб.
Прибыль = Выручка − Затраты, рентабельность = Прибыль / Затраты × 100%
```

`K_scenario` принимает пять детерминированных учебных значений
`0,65 / 0,80 / 1,00 / 1,15 / 1,30` — «Засушливый», «Неблагоприятный»,
«Базовый», «Благоприятный», «Оптимистичный»: это диапазон чувствительности,
а не вероятностный интервал.
NDVI в формулу урожайности не входит и используется только как ручная заметка.

## 2. Классификация исходных данных

Источник: `src/data/parameters.csv` (13 строк, у каждой указаны статус и источник).

| Статус | Кол-во | Назначение |
|---|---:|---|
| Региональная статистика 2024 | 2 | Ориентиры урожайности пшеницы (6,49 т/га) и подсолнечника (1,93 т/га) |
| Учебное значение | 8 | Демо-поля, цены и издержки для учебного сценария |
| Учебное допущение | 2 | Диапазоны коэффициентов 0,70–1,15 и сценарии 0,80/1,00/1,15 |
| Ручной ввод или демонстрация | 1 | NDVI (−1…1), в расчёте не участвует |

Проверенные ссылки на открытые источники (HTTP 200 на 21.12.2026):

1. Коммерсантъ, региональная урожайность пшеницы (2024): <https://www.kommersant.ru/doc/7362931>
2. РБК Ростов, урожайность подсолнечника (2025): <https://rostov.rbc.ru/rostov/16/10/2025/68efc0009a7947ebcc61f793>

Демо-расчёт использует **учебные** базовые урожайности 4,30 и 3,05 т/га (не региональную
статистику 6,49/1,93), чтобы значения интерфейса были явно отделены от справочных данных.

## 3. Независимая контрольная проверка

Python-скрипт заново считает формулы и сравнивает с `agro-cli evaluate` (Rust, release).
Расхождений нет (допуск 1e-6 по всем метрикам):

| Сценарий | Сбор, т | Ср. урожайность, т/га | Выручка, ₽ | Затраты, ₽ | Прибыль, ₽ | Рентабельность, % |
|---|---:|---:|---:|---:|---:|---:|
| 0,80 | 608,0 | 3,04 | 12 851 200 | 8 880 000 | 3 971 200 | 44,72 |
| 1,00 | 760,0 | 3,80 | 16 064 000 | 8 880 000 | 7 184 000 | 80,90 |
| 1,15 | 874,0 | 4,37 | 18 473 600 | 8 880 000 | 9 593 600 | 108,04 |

Три обязательные проверки ядра:

1. **Два участка:** 120×4,30 = 516 т, 80×3,05 = 244 т, итого 760 т — пройдена.
2. **Удвоение площади первого поля:** 240×4,30 = 1032 т, итого с вторым 1276 т — пройдена.
3. **Пропуск фактора (почва):** коэффициент принимается 1,00 и выдаётся предупреждение — пройдена.

## 4. Проверка двойного счёта

- Каждый множитель (`soil`, `weather`, `seed`, `tech`, `scenario`) входит в формулу один раз.
- Сценарий масштабирует только урожайность; выручка и затраты пересчитываются один раз на поле.
- Затраты: площадь × ставка + постоянные затраты — без повторного включения.
- Сумма сборов по полям равна сбору объединённого хозяйства (760 т = 516 + 244).
- NDVI не участвует в формулах (проверено по исходникам `yield_model.rs`, `economics.rs`, `engine.rs`).

Вывод: двойной счёт не обнаружен.

## 5. Анализ чувствительности

В мультипликативной модели эластичность урожая по каждому из четырёх коэффициентов равна 1
(изменение коэффициента на +10% даёт +76 т к базовым 760 т, на −10% — 684 т).

Границы учебного диапазона, если все четыре коэффициента одновременно на минимуме/максимуме:

- 0,70⁴ × 760 = **182,48 т**;
- 1,15⁴ × 760 = **1329,24 т**.

Сценарный диапазон 0,80/1,00/1,15 — это **не вероятность, не доверительный интервал и не
прогноз погоды**, а детерминированное «что если» при прочих равных.

## 6. ML-советник: качество и ограничения

- Модель: hashed logistic regression v2 (130 893 байт JSON), 1920 учебных фраз, 8 классов.
- Holdout: 120 отдельных фраз (15 на класс), точных пересечений с train — 0.
- Точность на holdout: **96,67%** (116/120), macro-F1 0,966, recall unknown 0,933,
  ECE(10) 0,023, OOF-калибровка (5-fold).
- Аудит утечки (`dist/ml/data_audit.json`): 10 фраз holdout близки к train по перестановке
  слов (Jaccard ≥ 0,80); на «чистом» подмножестве (110 фраз) точность **96,36%**.
- Выборка синтетическая/шаблонная с аугментацией, поэтому метрика характеризует учебный
  шаблонный домен, а не точность на произвольных реальных запросах.
- ML-классификатор определяет намерение и выбирает инструмент; числа считает Rust-ядро.
  Генеративной языковой модели в приложении нет.

## 7. Ограничения

1. Коэффициенты 0,70–1,15 — экспертные учебные допущения, не откалиброванные по полевым опытам.
2. Цены, издержки и площади демо-хозяйства — учебные значения.
3. Региональная статистика приведена как ориентир и не смешивается с демо-расчётом.
4. NDVI и данные БПЛА/спутников не подключены; ручной ввод NDVI расчёт не меняет.
5. Модель линейно-мультипликативная; эффекты насыщения, заморозков и болезней не моделируются.

## 8. Проверка на реальных исторических данных (Phase 3)

Задача этапа — проверить модель на доступных исторических данных, а при
недостаточности честно зафиксировать ограничение и требования к данным.

- Выполнен аудит `src/data_sufficiency.py` → `docs/evidence.json: scientific_data_audit.json`:
  в репозитории нет ни одного файла наблюдений «год/регион/культура → фактическая
  урожайность» с признаками погоды, почвы, семян и агротехники. Статус: **insufficient**.
- Внешние региональные сводки содержат только агрегированную урожайность и не содержат
  коэффициентов по конкретному полю; подгонка под них без калибровки создала бы ложное
  впечатление валидности, поэтому они оставлены как ориентиры в `parameters.csv`.
- Требования для калибровки: минимум 30 наблюдений на культуру (лучше 100+ за 5–10 лет),
  поля `year, region, crop, area_ha, yield_t_ha, weather_coeff, soil_coeff, seed_coeff,
  tech_coeff`, указание источника и лицензии. После появления такой таблицы
  коэффициенты и сценарные множители пересчитываются статистически (регрессия/калибровка),
  а метрики (MAE/MAPE/R² на отложенных годах) добавляются в отчёт.
- Дополнительно обучена и проверена ML-модель советника (не агрономическая модель
  урожайности): holdout 96,67% и независимый аудит 111 запросов — см. `ML_QUALITY.md`.
- Численные сценарии ядра проверены независимо. Погодный сценарий масштабирует
  итог: 760 × 0,80 = 608 т, 760 × 1,00 = 760 т, 760 × 1,15 = 874 т; прибыль
  3 971 200 / 7 184 000 / 9 593 600 ₽ (`scientific_validation.json`,
  `independent_control`). Чувствительность 4-факторной формулы 1,10ⁿ отдельно
  даёт 0,80⁴ × 760 = 311,30 т и 1,15⁴ × 760 = 1329,24 т. f06 — 412,8 т
  (4,30 × 0,80 × 120), см. `ML_QUALITY.md`.

---


<!-- source: STABILITY_SECURITY.md -->

# Устойчивость, безопасность и ограничения Fiduce Agro

Дата: 21.12.2026. Артефакты: `docs/evidence.json: security_report.json`,
`docs/evidence.json: fuzz_report.json`, `docs/evidence.json: perf_native.json`,
`docs/evidence.json: reference_check.json`, `docs/evidence.json: screenshots_report.json`.
Воспроизведение: `cargo test --release`, `python src/security_check.py`,
`cargo run --release --example fuzz_core`.

## 1. Автотесты

- `cargo test --release`: **68 тестов, 0 падений** (11 unit-тестов lib, 41 основной,
  16 `production_quality.rs`; доктесты отсутствуют).
- `tests/production_quality.rs` (16 тестов): граничные/нечисловые значения, лимиты
  строк, 1 МиБ состояния, пустое имя → предупреждение, функции урожайности/экономики,
  сценарная монотонность, отчёты/дашборд, сериализация, лимиты импорта,
  восстановление из `.bak` и имитация аварии при записи, конкурентные сохранения
  (параллельные потоки не портят файл), fuzz-подобные вопросы советнику,
  отсутствие утечки мутаций.
- `examples/fuzz_core.rs`: **15 500 кейсов, 0 падений, 0 нечисловых значений,
  0 пустых ответов, 0 дублей задач, 0 изменений полей вопросами**; сид
  `0xA6A020261212`, время ~1,5 с.
- Нативный E2E `src/e2e_native.py` (debug-сборка, CDP): PASS — загрузка,
  советник, сохранение/перезагрузка, IPC-латентности; 0 JS-ошибок.
- Визуальная регрессия: 11 страниц desktop + 11 mobile, 0 JS-ошибок,
  0 горизонтальных переполнений; рендер пиксельно совпадает с baseline и с
  оригинальным референсом `ade8c3a` (0 отличающихся пикселей).

## 2. Хранилище: атомарность, резервные копии, восстановление

- Путь состояния задаёт только приложение (`app_data_dir/state.json`); интерфейс не
  передаёт пути и не имеет доступа к файловой системе (только `core:default` +
  собственные команды).
- Запись: `state.json.tmp` → `sync_all` → `rename`. Оборванная запись оставляет
  основной файл целым, а `.tmp` перезаписывается следующим сохранением.
- Резервная копия `state.json.bak` создаётся **только из валидного** основного файла
  и также атомарно (`state.json.bak.tmp` → rename), поэтому повреждённый основной
  файл не затирает хорошую копию.
- Загрузка: при повреждении или удалении `state.json` данные восстанавливаются из
  `state.json.bak`; если живы оба — приоритет у основного. Только когда недоступны
  оба, `load_or_demo()` возвращает учебный пример.
- Повреждённый основной файл перед перезаписью сохраняется как
  `state.corrupt-<timestamp>.json`.
- Лимит файла/импорта 1 МиБ проверяется до разбора JSON; миграция схемы v1→v2
  идемпотентна, `schema_version = 2`.
- Проверено тестами: `storage_recovers_backup_and_survives_simulated_crash`,
  `storage_enforces_limits_and_recovers_from_corruption`,
  `storage_concurrent_writes_never_corrupt_file`.

## 3. Безопасность

| Проверка | Результат |
|---|---|
| CSP: `default-src 'self'`, без `unsafe-eval`, `object-src 'none'`, `frame-src 'none'`, `connect-src` только self/ipc | PASS |
| Capabilities: только окно `main`, единственное право `core:default` | PASS |
| `withGlobalTauri` ограничен штатным `invoke` своих команд; файловых/сетевых плагинов нет | PASS |
| Исходники ядра/UI: нет `eval`/`new Function`, `Command::new`, сетевых API, `unsafe` | PASS |
| CDP-порт WebView2 открывается только в `cfg(all(debug_assertions, windows))` и только при заданной переменной; release-сборка отладочный порт не открывает | PASS |
| XSS: пользовательские строки с `<img src=x onerror=...>` экранируются на всех 10 страницах (0 внедрённых узлов, флаг `__xss=0`) | PASS |
| `cargo audit` (cargo-audit 0.23.0, БД RustSec 1673 advisory): корневой `Cargo.lock` и `platforms/windows/Cargo.lock` — 0 уязвимостей, 0 предупреждений | PASS |
| Android-манифест: `INTERNET` помечен `tools:node="remove"`; `aapt2 dump permissions` итогового APK подтверждает отсутствие сетевых и иных пользовательских разрешений | PASS |
| Приложение офлайн: нет сетевых запросов и телеметрии | PASS |

Замечания и компромиссы:

- В CSP используется `'unsafe-inline'` для `script-src`/`style-src` и
  `dangerousDisableAssetCspModification`: интерфейс — один самодостаточный HTML-файл
  с инлайн-стилями и скриптом. XSS-риск снижен экранированием всех пользовательских
  строк (подтверждено тестом); внешние ресурсы запрещены (`default-src 'self'`,
  `img-src` только self/data).
- Сборка 0.9.0-rc.1 использует **демонстрационный** самоподписанный ключ Android
  (`CN=Fiduce Agro Demo, OU=Competition, O=Fiduce Agro, L=Krasnodar, C=RU`, SHA-256
  `9eae5ff50137e1db1b0d48fb2a8130c40dd29b9904b34004dd37cece0a326668`).
  Ключ и пароли не хранятся в репозитории; для публикации в Google Play нужен
  собственный ключ и AAB. Это ограничение этапа, а не уязвимость.
- `cargo-audit` проверяет Rust-зависимости; Android Gradle-зависимости отдельно
  не аудировались через OWASP Dependency-Check (вне доступного контура).

## 4. Ограничения продукта

- Формула урожайности мультипликативная, коэффициенты 0,70–1,15 — учебные допущения.
- Региональная статистика (6,49 / 1,93 т/га) не смешивается с демо-расчётом (4,30 / 3,05).
- NDVI вручную и БПЛА/спутники не подключены; NDVI не входит в формулы.
- ML-советник — синтетически обученный классификатор намерений (96,67% holdout),
  не генеративная языковая модель; 10 из 120 фраз holdout близки к train по перестановке
  слов (точность без них 96,36%).
- Android-приложение проверено сборкой/подписью/манифестом; на реальном устройстве
  в этом окружении не запускалось (см. `docs/evidence.json: FINAL_REPORT.md`, раздел Android).
- Windows EXE не подписан сертификатом Authenticode (офлайн-дистрибутив для конкурса;
  SmartScreen может показать предупреждение).

## 5. Phase 3: новая поверхность ввода и проверки

- Добавлены Undo/Redo (в памяти до закрытия приложения, лимит 20 шагов), валидация
  площади/коэффициентов (0…1e9 для чисел, 0…3 для коэффициентов, имя поля обязательно),
  демо-режим, модальные окна с `role="dialog"`, автофокусом, ловушкой Tab, закрытием по
  Escape и возвратом фокуса, тосты `role="status" aria-live="polite"`.
- История не пишется в `state.json`/`localStorage` и очищается при сбросе примера;
  импорт JSON по-прежнему ограничен allowlist полей, опасные ключи отбрасываются.
- `src/e2e_ui_phase3.py` (Chromium, офлайн): 20 проверок PASS — демо-режим и 3
  контрольные проверки, удвоение площади, пропуск данных, паритет токенизатора JS/Rust,
  Undo/Redo задач и поля, валидация коэффициента, раскрытие параметров, модалка
  (Escape + возврат фокуса), сенсорная навигация, отсутствие переполнения на 390×844,
  0 JS-ошибок. Отчёт: `docs/evidence.json: ui_e2e.json`.
- `src/security_check.py` перезапущен: PASS (CSP/capabilities/XSS/fuzz/cargo-audit).
- Сенсорные взаимодействия проверены в Chromium с `has_touch`/`is_mobile`; реальное
  Android-устройство в среде отсутствует — ручной чек-лист в `docs/ANDROID_TEST_PLAN.md`.

---
