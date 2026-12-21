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
| `fiduce-agro/FiduceAgro.html` | 235 611 | `d97ae7e0…1e1d6e20` |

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

`docs/reports/release_manifest.json` + `dist/`:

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
