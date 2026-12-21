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
| `docs/design-reference/baseline/desktop-1440x1000.png` | 1440×1000 | `7b6091324f0b8495` |
| `docs/design-reference/baseline/mobile-390x844.png` | 390×844 | `17cb0eccbf7c6bbb` |

Полные SHA-256 находятся в `docs/design-reference/baseline` и фиксируются в
`docs/reports/release_manifest.json`.

## Проверки после overnight-изменений

- `scripts/reference_check.py`: `PASS`, `cur↔baseline = 0 px` на desktop и mobile.
- `scripts/visual_regression.py`: `PASS (pixel-identical to approved baseline)`.
- Скриншоты сохраняются в `docs/design-reference/current/`; исходный эталонный
  снимок не перезаписывается.
- Спецификация: остаётся светлая академическая тема (фон `#f1f2f3`, зелёный
  `#08633b`, карточки `#fafafa`), фиксированные размеры и сетка эталона.
  Изменения overnight не меняют статический кадр в reduced-motion режиме.

Ограничение: без оригинального референса нельзя дополнительно подтвердить
субъективное соответствие («premium organic academic clarity»); объективно
подтверждены неизменность baseline-пикселей и прохождение motion/UX-тестов.
