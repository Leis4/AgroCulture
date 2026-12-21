# Secure & Clean Code Quality (overnight check)

## Тесты и проверки (фактические результаты)

| Проверка | Команда | Результат |
|---|---|---|
| Rust unit | `cargo test --release --lib` | 7 passed (ML, storage, knowledge, …) |
| Rust contract | `cargo test --release --test core_contract` | 35 passed |
| Rust production | `cargo test --release --test production_quality` | 16 passed (включая KB и advisor) |
| UI E2E | `python scripts/e2e_ui_phase3.py` | `ui_e2e.json`: PASS, 20/20 проверок |
| Reference | `python scripts/reference_check.py` | `reference_check.json`: PASS, 0 px |
| Visual regression | `python scripts/visual_regression.py` | PASS, 0 px |
| Motion | `python scripts/motion_check.py` | PASS, 0 running after 820 ms |
| Banner motion | `python scripts/banner_motion_check.py` | PASS, 11/11 |
| Responsive | `python scripts/responsive_qa.py` | PASS, 5 ширин × 12 экранов, 0 overflow |
| Memory stress | `python scripts/memory_stress.py` | PASS, heap +64 КБ после 1000 циклов |
| Security | `python scripts/security_check.py` | PASS, fuzz 15500, XSS 0, cargo-audit 0 vuln |
| Android verify | `python scripts/verify_android.py` | PASS, v2 signed, no INTERNET |
| Native E2E | `python scripts/e2e_native.py 9333` | `NATIVE_E2E_OK`, JS errors 0 |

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
  `examples/mem_probe.rs`, `scripts/{responsive_qa,memory_stress,banner_motion_check,verify_android}.py`.
  Логика motion вынесена в CSS-токены и компактные JS-функции с cleanup.
- Нет новых runtime-зависимостей; dev-зависимости Python прежние.
- Осознанные компромиссы: JS-фолбэк БЗ не подключён (только native);
  `prefers-reduced-transparency` проверен через CDP (Playwright Python не
  принимает параметр напрямую).
- TODO/известные ограничения перечислены в `OVERNIGHT_LAB_REPORT.md` и
  `release_manifest.json.known_limitations`.
