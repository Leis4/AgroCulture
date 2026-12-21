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
| Rust-ядро, 3 проверки, экономика, сценарии | Готово | 53 теста, 0 падений; независимый расчёт Python совпал с Rust |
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
- `scripts/scientific_validation.py`: независимый Python-расчёт всех сценариев и полей,
  проверка чувствительности (эластичность = 1), границ диапазона (182,48–1329,24 т),
  двойного счёта, статусов и источников `parameters.csv`; ссылки на источники проверены
  (HTTP 200). Результат: **PASS**.

### 2.2 ML

- `ml/evaluation/audit_model.py`: размеры и уникальность train (1920) / holdout (120),
  0 точных пересечений, 10 почти-дубликатов (Jaccard ≥ 0,80), точность на holdout
  **96,67%**, на чистом подмножестве — **96,36%** (106/110), проверка отсутствия чтения
  holdout обучением. Результат: **PASS**.
- `docs/reports/ML_QUALITY.md`: сравнение 3 кандидатов (NB 86,67% / SVM 96,67% /
  hashed LR 97,5% raw, 96,67% с порогом) и обоснование выбора v2; честно указано, что
  выборка синтетическая.

### 2.3 Интерфейс, motion, производительность UI

- Исправлена деградация на больших хозяйствах: пагинация форм полей по 100 и лимит
  первых 100 строк в таблицах/NDVI с пояснением, что итог рассчитан по всем полям.
  Сценарии и дашборд используют кэшированный `total()`. Для 2 полей внешний вид не
  изменился ни на пиксель.
- `scripts/perf_ui.py`: 2 / 100 / 1000 / 10 000 полей, desktop + mobile, 3 прогона,
  проверка JS-ошибок и overflow → `docs/reports/perf_ui.json` PASS.
- `scripts/reference_check.py`: доказано, что baseline действительно совпадает с
  оригинальным прототипом (`orig↔baseline = 0 px`), а текущая сборка попиксельно равна
  оригиналу (0 px) — визуальные изменения сведены к нулю.
- Motion-проверки, скриншоты 11+11 страниц, e2e-нативный тест — PASS.

### 2.4 Нативная интеграция, сборки, безопасность

- Windows: `scripts/build_windows.ps1` (pack → UI → cargo release → `dist/windows/FiduceAgro.exe`).
  Release-сборка запущена и проверена: окно «Fiduce Agro» отвечает, 24 МБ Working Set /
  4,8 МБ Private, штатное закрытие.
- Tauri E2E (debug + CDP): загрузка, 0 JS-ошибок, советник, сохранение площади 77,5 га
  через Rust-хранилище и перезагрузка, IPC 12–15 мс → `docs/reports/perf_native.json`.
- Android: добавлен `#[cfg_attr(mobile, tauri::mobile_entry_point)]`; release-сборка
  ARM64 с демонстрационным ключом (вне репозитория), APK v2-подписан, v2 signature,
  `arm64-v8a`, minSdk 24/targetSdk 36. `INTERNET` удалён из манифеста (проверено `aapt2`).
  Скрипты: `scripts/prepare_android.py`, `scripts/build_android.ps1`.
- Безопасность: `scripts/security_check.py` PASS — CSP, capabilities, отсутствие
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
cargo test --release                                  # 53 passed
cargo run --release --example fuzz_core               # 15500 cases, 0 panics
cargo run --release --example bench_core              # docs/reports/perf_core.json
python scripts/scientific_validation.py               # PASS
python ml/evaluation/evaluate_advisor.py              # см. latest_report.json
python ml/evaluation/audit_model.py                   # PASS
python scripts/visual_regression.py                   # PASS, 0 px
python scripts/reference_check.py                     # PASS, 0 px vs original
python scripts/motion_check.py                        # PASS
python scripts/capture_screens.py                     # PASS
python scripts/perf_ui.py                             # PASS
python scripts/security_check.py                      # PASS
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
