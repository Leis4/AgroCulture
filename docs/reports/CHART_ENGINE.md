# Chart Engine & Micro-visualizations

## Решение

В приложении нет тяжёлой chart-библиотеки. Используется существующий лёгкий
SVG-рендер в `fiduce-agro/app.html` + Rust-функция `forecast_chart` (7/30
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
