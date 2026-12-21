# AgroCalculator

Офлайн-калькулятор для агрорасчётов: ядро на Rust, интерфейс Fiduce Agro (ПК + мобилка), светофор и агент.

## Структура

```
src/
  core/     Участник 1: ядро на Rust, офлайн-калькулятор, формулы, автотесты
  ui/       Участник 2: интерфейс Fiduce Agro (ПК + мобилка), светофор, агент
  main.rs   общая точка входа (трогать только при стыковке)
docs/       Участник 3: таблицы параметров, экономика, 3 проверки, PDF-презентация
Cargo.toml  зависимости Rust
README.md   инструкция запуска + контрольный пример
.gitignore  чтобы не заливать мусор (target/, кэш и т.д.)
```

## База прототипа (Fiduce Agro)

В папке [`fiduce-agro/`](fiduce-agro/) лежит рабочий учебный прототип 0.1 с выбранным референс-дизайном: интерфейс Fiduce Agro (ПК + мобилка), готовые сборки под Windows/Android и их исходники.

- Быстрый запуск на ПК: открыть `fiduce-agro/FiduceAgro.html` в браузере или запустить `fiduce-agro/FiduceAgro.exe`.
- Android: `fiduce-agro/FiduceAgro.apk` (тестовая самоподписанная сборка).
- Подробности, формулы, сборка и проверки: [`fiduce-agro/README_RU.md`](fiduce-agro/README_RU.md).
- Исходники интерфейса: `fiduce-agro/app.html`, `field-art.jpg`, `logo.jpg`, `model.json`; пересборка автономного HTML: `python fiduce-agro/pack.py`.

## Запуск

Нужен установленный Rust (https://rustup.rs).

```bash
cargo run
```

Сборка:

```bash
cargo build --release
```

## Контрольный пример

Запуск `cargo run` должен вывести:

```
AgroCalculator: общая точка входа
```

## Как работать

1. `git pull` перед началом работы.
2. Каждый участник меняет только свою папку (`src/core`, `src/ui`, `docs`).
3. `src/main.rs` трогаем только при стыковке.
4. Коммит и `git push` после проверки.
