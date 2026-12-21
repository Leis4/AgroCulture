# Motion System — Fiduce Agro

Цель overnight-цикла: сделать движение «дорогим», но не менять статический
кадр эталона и не создавать постоянную нагрузку. Все тайминги сведены в одну
шкалу CSS custom properties в `fiduce-agro/app.html`:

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

Баннер `.hero` использует один существующий растровый слой `::after` (без
новых изображений и без тяжёлых WebGL/Canvas):

1. **Intro** — `mHeroReveal` 520 ms: opacity 0→1 и transform `translateY(5px)
   scale(1.025)` → `none`. Запускается один раз при входе на главную, класс
   снимается через 600 ms; затем слой статичен.
2. **Наведение на CTA** — кнопка «Запустить расчёт» включает `m-hero-live` и
   масштаб фонового слоя 1.014 на 200 ms.
3. **Pointer spatial response** — при движении указателя слой смещается не
   более ±3,2 px по X и ±2,2 px по Y (1.008 scale); только `transform`,
   composited layer включается на время жеста и выключается через 240 ms.
4. **Scroll depth** — при скролле главной до ±2,5 px по Y; возврат и снятие
   слоя через 120/240 ms. Подключён только для fine pointer (`hover:hover`).
5. **CTA** — переход на «Поля и расчёт» выполняется сразу, без задержки;
   экран получает направленный переход `m-page-fwd` (230 ms).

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

- `prefers-reduced-motion: reduce` → ни одного класса/анимации баннера.
- `document.hidden` → `visibilitychange` останавливает rAF-счётчики, снимает
  hero-классы и переменные; при возврате движение переинициализируется.
- `navigator.connection.saveData` → движение отключено.
- `navigator.getBattery()`: при разряде ≤20% и без зарядки движение отключено.
- `IntersectionObserver` следит за баннером: вне viewport слой останавливается.
- Нет бесконечных CSS-анимаций и постоянного `requestAnimationFrame`.

## Доказательства

- `docs/reports/motion_report.json` — `PASS`: все экраны, 0 running-анимаций
  после 820 ms, 0 незавершённых карточек, reduced-motion 12/12.
- `docs/reports/banner_motion.json` — `PASS`, 11 проверок: intro, покой,
  hover, scroll, CTA, visibilitychange, reduced motion, glass fallback.
- `docs/reports/reference_check.json` — 0 отличающихся пикселей.
- `docs/reports/perf_frame.json` — 90 Гц, long frames = 0 во всех сессиях.
