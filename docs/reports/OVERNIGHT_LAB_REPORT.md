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
  и `--ease-out/standard` в `fiduce-agro/app.html`.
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
- `ml/evaluation/compare_models.py`: 5 моделей (NB, ComplementNB, LinearSVM,
  HashedLogReg, HashedMLP32), добавлены latency и integration-заметки.
  Выбранная модель не менялась; `model.json` SHA-256 прежний.
- `knowledge/knowledge_base.json` (11 статей: pH, севооборот, норма высева,
  удобрения, фитосанитария, хранение зерна, NDVI, формула, экономика,
  сценарии, БПЛА) + `src/core/knowledge.rs`.
- В `advisor.rs` добавлен детерминированный поиск по ключевым фразам до
  аналитических/ML инструментов; ответ содержит источник, дату, достоверность,
  ограничения. Тесты: `knowledge::tests` (2 unit), production-тест на
  NDVI/pH/числовой вопрос.
- Подробно: `MODEL_ML.md`, `KNOWLEDGE_BASE.md`, `GLOBAL_RESEARCH.md`.

### 3.4 WebView memory, frame perf, responsive QA
- `scripts/responsive_qa.py`: 5 ширин (320/360/390/412/480) × 12 экранов +
  keyboard 360×420: 0 overflow, 0 offenders, 0 clipped, bottomnav ≥44 px.
- `scripts/memory_stress.py`: 1000 переключений + 300 модалок + 100 циклов
  задач; после GC/стабилизации DOM 214 → 214, heap +64 КБ, 0 running anims.
- `perf_frame.py`: 84–90 fps, long tasks 0; `perf_ui.json`: PASS.
- Подробно: `MEMORY_REPORT.md`, `FRAME_PERF.md`, `ANDROID.md`.

### 3.5 Science
- `scientific_validation.py`: PASS (608/760/874 т, статусы параметров).
- Добавлены отчёты `SCIENTIFIC_MODEL.md`, `HISTORICAL_VALIDATION.md`,
  `SCENARIO_ENGINE.md`, `CHART_ENGINE.md`; данные не выдумывались, внешние
  источники описаны как план с лицензионными оговорками.

### 3.6 Release engineering
- Windows: `scripts/build_windows.ps1` → `dist/windows/FiduceAgro.exe`
  `3 282 944 Б`, SHA-256 `DCD62CC0…54BDD840`.
- Android: `scripts/build_android.ps1` → `dist/android/FiduceAgro.apk`
  `6 259 671 Б`, SHA-256 `6B777152…AAC5417`, v2 signed, verify PASS.
- Desktop offline HTML: `dist/desktop/index.html` `236 671 Б`,
  SHA-256 `C579487D…F1A9CF5`.
- `scripts/release_manifest.py` → `docs/reports/release_manifest.json`,
  `dist/checksums.sha256`, `dist/BUILD_INFO.json`, `dist/README_RU.md`.
- Native E2E (debug CDP): `NATIVE_E2E_OK`; system perf: холодное окно 66,1 мс,
  idle CPU 0,39% одного ядра, GPU 0,0%; `perf_native_system.json`.
- Android verify: `scripts/verify_android.py` PASS.

## 4. Проверки (сводка)

| Проверка | Результат | Файл |
|---|---|---|
| Rust unit/contract/production | 7 / 35 / 16 passed | `cargo test --release` |
| UI E2E Phase 3 | PASS, 20/20 | `docs/reports/ui_e2e.json` |
| Reference check | PASS, 0 px | `docs/reports/reference_check.json` |
| Visual regression | PASS, 0 px | `docs/reports/screenshots_report.json` |
| Motion check | PASS | `docs/reports/motion_report.json` |
| Banner motion | PASS, 11/11 | `docs/reports/banner_motion.json` |
| Responsive QA | PASS | `docs/reports/responsive_qa.json` |
| Memory stress | PASS | `docs/reports/memory_stress.json` |
| Security | PASS (fuzz 15500, XSS 0) | `docs/reports/security_report.json` |
| Frame perf | PASS | `docs/reports/perf_frame.json` |
| Native E2E | NATIVE_E2E_OK | `docs/reports/perf_native.json` |
| Native system perf | измерено (66,1 мс окно) | `docs/reports/perf_native_system.json` |
| Android verify | PASS | `docs/reports/android_verification.json` |
| Scientific validation | PASS | `docs/reports/scientific_validation.json` |
| Data sufficiency | insufficient (честно) | `docs/reports/scientific_data_audit.json` |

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
python scripts/build_desktop_ui.py
python scripts/e2e_ui_phase3.py
python scripts/reference_check.py
python scripts/visual_regression.py
python scripts/motion_check.py
python scripts/banner_motion_check.py
python scripts/responsive_qa.py
python scripts/memory_stress.py
python scripts/security_check.py
python scripts/scientific_validation.py
python scripts/data_sufficiency.py
python scripts/perf_frame.py
python scripts/release_manifest.py
```
