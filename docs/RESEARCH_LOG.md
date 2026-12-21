# Research Log

## 2026-12-22 — Overnight engineering lab

### Исследование и решения

1. **Motion-система.** Изучены CSS-токены/WAAPI и ограничения reduced-motion/
   transparency; внешние motion-библиотеки отклонены как избыточные. Внедрены
   токены `--m-*`, одноразовый баннерный `mHeroReveal`, spatial response на
   pointer/CTA/scroll только на время жеста, fallback liquid glass. Доказательства:
   `reports/MOTION_SYSTEM.md`, `banner_motion.json`, `perf_frame.json`.

2. **Наносекундные бенчмарки.** Собственный batch-harness на `Instant` +
   `std::hint::black_box`, p50/p95/p99; Criterion не подключался для экономии
   dev-дерева. Найдено дублирование расчёта в `calc_field` (−36,5%): 176,25 →
   111,90 нс. Компонентный разбор evaluate показал доминирование строковых и
   аналитических проходов на 1000 полях. `Criterion`-совместимость при
   необходимости добавляется отдельно. См. `reports/NANOSECOND_BENCHMARKS.md`.

3. **Incremental computation.** Для 2–100 полей evaluate ≤1,13 мс (ниже кадра),
   а commit упирается в атомарную запись (~3,16 мс). Кэш по fingerprint полей
   не внедрён ради сохранения атомарного контракта; зафиксирован дизайн
   `IncrementalEngine` для 1000+ полей. См. `reports/INCREMENTAL_COMPUTATION.md`.

4. **Binary engineering.** `opt-level=3` ускоряет evaluate_1000 с 11,38 до
   5,76 мс, но пример растёт с 606 720 до 830 976 Б (+37%). Сохранён `z` для
   релиза; рекомендован гибридный профиль `agro-core=3` + Tauri `z` после
   реального профиля 1000+ полей. См. `reports/BINARY_ENGINEERING.md`.

5. **Память.** Процесс ядра: 2 поля 4,48 МБ WS, 1000 полей 8,81 МБ, 10 000 —
   пик 46,4 МБ, после drop 5,25 МБ. WebView: 1000 переключений + 300 модалок
   дают +64 КБ heap и 0 роста DOM. См. `reports/MEMORY_REPORT.md`.

6. **ML.** Сравнено 5 кандидатов: NB, ComplementNB, LinearSVM, HashedLogReg
   v2, HashedMLP32. Выбранный hashed LogReg: holdout 97,5% / macro-F1 0,975,
   131 КБ, ~0,27 мс/фраза Python и ~15,6 мкс Rust; MLP хуже и в 5 раз больше.
   Трансформеры отклонены для офлайн-приложения. См. `reports/MODEL_ML.md`.

7. **Knowledge base.** 11 статей JSON с полями id/тема/аудитория/источник/дата/
   достоверность/содержание/ограничения + ключевые фразы; встроены в Rust-ядро
   через `include_str!`; советник использует `knowledge::find` до ML-фолбэка.
   См. `reports/KNOWLEDGE_BASE.md`.

8. **Внешние данные и научная строгость.** Проверены доступные в репозитории
   данные: исторической таблицы урожайности нет (`insufficient`). Описаны
   открытые источники (Росстат, Open-Meteo, NASA POWER, Copernicus, FAO,
   openagrar, Eurostat/USDA) с лицензионными оговорками и план валидации.
   См. `reports/GLOBAL_RESEARCH.md`, `reports/HISTORICAL_VALIDATION.md`.

9. **Android/Windows/runtime.** Пересобраны EXE и APK, проверена v2-подпись,
   отсутствие INTERNET, синхронность UI asset; Native E2E OK; проверены ширины
   320–480 px и клавиатура. См. `reports/ANDROID.md`, `reports/RUNTIME_ENGINEERING.md`.

### Неопределённости и что потребует решения пользователя

- Заменить ли демонстрационный Android-ключ на постоянный production-keystore
  (сейчас переустановка поверх старого RC невозможна).
- Нужен ли гибридный профиль `opt-level=3` для ядра и пересборка релиза.
- Нужна ли синхронизация БЗ в JS-фолбэк и доступ к внешним данным (потребует
  согласования сети/лицензий).
- Утверждение нового референса, если планируется менять статический дизайн
  (сейчас baseline заморожен, 0 px изменений).
