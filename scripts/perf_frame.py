"""Замер плавности интерфейса Fiduce Agro на реальном дисплее (Chromium, 90 Гц).

Запускает видимый Chromium 1440×1000 (аппаратное ускорение, реальная частота
обновления), открывает `dist/desktop/index.html` и снимает интервалы
requestAnimationFrame + Long Tasks API для сценариев:

- покой на главном экране;
- переходы по всем 12 экранам с анимациями появления;
- аналитика с отрисовкой графика;
- переключение погодных сценариев;
- открытие/закрытие модального окна поиска;
- прокрутка главного экрана.

Запуск: python scripts/build_desktop_ui.py && python scripts/perf_frame.py
Результат: docs/reports/perf_frame.json. Сеть и Node.js не используются.
"""
from __future__ import annotations

import json
import pathlib
import platform
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "dist" / "desktop" / "index.html"
OUT = ROOT / "docs" / "reports" / "perf_frame.json"

PAGES = ["home", "fields", "analytics", "scenarios", "tasks", "drones", "reports", "formulas", "assistant", "settings", "more", "demo"]

RECORD = """async ({id, ms, script, pages, budget_ms}) => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const frames = [];
  const longTasks = [];
  let last = performance.now();
  let running = true;
  const obs = new PerformanceObserver((list) => {
    for (const e of list.getEntries()) longTasks.push(e.duration);
  });
  try { obs.observe({entryTypes: ['longtask']}); } catch (e) {}
  function tick(now) {
    if (!running) return;
    frames.push(now - last);
    last = now;
    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
  const started = performance.now();
  if (script) await (new Function('wait', 'pages', 'return (' + script + ')(wait, pages)'))(wait, pages);
  await wait(ms);
  running = false;
  obs.disconnect();
  const data = frames.slice(2);
  const sorted = [...data].sort((a, b) => a - b);
  const pct = (p) => sorted.length ? sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * p))] : 0;
  const avg = data.reduce((a, b) => a + b, 0) / Math.max(1, data.length);
  return {
    id,
    wall_ms: +(performance.now() - started).toFixed(1),
    frames: data.length,
    avg_interval_ms: +avg.toFixed(2),
    fps: +(1000 / Math.max(0.001, avg)).toFixed(1),
    p50_interval_ms: +pct(0.50).toFixed(2),
    p95_interval_ms: +pct(0.95).toFixed(2),
    p99_interval_ms: +pct(0.99).toFixed(2),
    max_interval_ms: +(Math.max(0, ...data)).toFixed(2),
    missed_frames: data.filter((x) => x > Math.max(16.7, budget_ms * 1.5)).length,
    missed_frame_pct: +(100 * data.filter((x) => x > Math.max(16.7, budget_ms * 1.5)).length / Math.max(1, data.length)).toFixed(2),
    long_tasks: longTasks.length,
    max_long_task_ms: +(Math.max(0, ...longTasks)).toFixed(1)
  };
}"""

INPUT_LATENCY = """async () => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const nextFrame = () => new Promise((r) => requestAnimationFrame(() => r(performance.now())));
  const navButtons = [['Поля', 'fields'], ['Аналитика', 'analytics'], ['Главная', 'home']];
  const samples = [];
  go('home'); await wait(350);
  const btns = [...document.querySelectorAll('.bottomnav button, .side button')];
  const target = (label) => btns.find((b) => b.textContent.includes(label));
  for (let i = 0; i < 3; i++) {
    for (const [label] of navButtons) {
      const b = target(label);
      if (!b) continue;
      await nextFrame();
      const t0 = performance.now();
      b.click();
      await nextFrame();
      samples.push(performance.now() - t0);
      await wait(60);
    }
  }
  go('fields'); await wait(250);
  const input = document.querySelector('input[name="name"]');
  let inputSamples = [];
  if (input) {
    for (let i = 0; i < 10; i++) {
      const t0 = performance.now();
      input.focus();
      input.value = 'Поле ' + i;
      input.dispatchEvent(new Event('input', {bubbles: true}));
      await nextFrame();
      inputSamples.push(performance.now() - t0);
      await wait(30);
    }
  }
  const stats = (a) => {
    const s = [...a].sort((x, y) => x - y);
    const at = (p) => s.length ? +s[Math.min(s.length - 1, Math.floor(s.length * p))].toFixed(2) : 0;
    return {count: s.length, avg_ms: +(s.reduce((x, y) => x + y, 0) / Math.max(1, s.length)).toFixed(2),
            p50_ms: at(0.5), p95_ms: at(0.95), max_ms: s.length ? +s[s.length - 1].toFixed(2) : 0};
  };
  return {click_to_next_frame: stats(samples), input_to_next_frame: stats(inputSamples)};
}"""


def main() -> int:
    if not HTML.exists():
        raise SystemExit("Нет dist/desktop/index.html — сначала python scripts/build_desktop_ui.py")
    url = HTML.resolve().as_uri()
    pages_json = json.dumps(PAGES)
    sessions = [
        ("idle_home", None, 1800),
        ("page_transitions", """async (wait, pages) => { for (const p of pages) { go(p); await wait(260); } }""", 300),
        ("analytics_chart", """async (wait) => { go('analytics'); await wait(950); }""", 200),
        ("scenario_switching", """async (wait) => { go('scenarios'); await wait(700); for (let i = 0; i < 6; i++) { scenarioMode = [1, .8, 1.15, .65, 1.3][i % 5]; render(); await wait(320); } }""", 150),
        ("modal_open_close", """async (wait) => { go('more'); await wait(350); for (let i = 0; i < 3; i++) { searchDialog(); await wait(250); closeModal(); await wait(200); } }""", 150),
        ("home_scroll", """async (wait) => { go('home'); await wait(500); window.scrollTo(0, document.body.scrollHeight); await wait(350); window.scrollTo(0, 0); await wait(350); }""", 200),
    ]
    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=False,
            args=["--window-size=1440,1000", "--window-position=20,20"],
        )
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        js_errors: list[str] = []
        page.on("pageerror", lambda e: js_errors.append(str(e)))
        page.goto(url)
        page.wait_for_timeout(700)
        screen = page.evaluate("() => ({w: screen.width, h: screen.height, dpr: devicePixelRatio})")
        # Базовая частота дисплея по 180 кадрам покоя.
        rate = page.evaluate(
            """() => new Promise((r) => { const t = []; let last = performance.now();
              function f(now) { t.push(now - last); last = now;
                if (t.length < 180) requestAnimationFrame(f);
                else { const s = t.slice(20); r(1000 / (s.reduce((a,b)=>a+b,0)/s.length)); } }
              requestAnimationFrame(f); })"""
        )
        budget_ms = 1000.0 / max(1.0, rate)
        for sid, script, tail in sessions:
            results.append(page.evaluate(RECORD, {"id": sid, "ms": tail, "script": script, "pages": PAGES, "budget_ms": budget_ms}))
        # Задержка ввода: клик по навигации и ввод в поле → следующий кадр.
        latency = page.evaluate(INPUT_LATENCY)
        bversion = browser.version
        browser.close()

    refresh = round(rate, 1)
    frame_budget = 1000.0 / max(1.0, refresh)
    failures = []
    for r in results:
        # Допускаем отдельные пики до двух кадров; p95 не должен выходить за 2× бюджета.
        if r["p95_interval_ms"] > frame_budget * 2.0 + 1.0:
            failures.append(f"{r['id']}: p95={r['p95_interval_ms']}ms > 2 кадров")
        if r["max_long_task_ms"] > 100:
            failures.append(f"{r['id']}: long task {r['max_long_task_ms']}ms")
    report = {
        "engine": f"Chromium headed {bversion}",
        "environment": {
            "os": platform.platform(),
            "viewport": screen,
            "refresh_hz_measured": refresh,
            "frame_budget_ms": round(frame_budget, 2),
        },
        "sessions": results,
        "input_latency": latency,
        "js_errors": js_errors,
        "failures": failures,
        "result": "PASS" if not failures and not js_errors else "FAIL",
        "note": "Замер на реальном окне 1440×1000 с аппаратным ускорением; Long Tasks API фиксирует задачи >50 мс.",
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"FRAME PERF: {report['result']} (display ~{refresh} Hz, budget {frame_budget:.2f} ms)")
    for r in results:
        print(f"  {r['id']:20} fps={r['fps']:5.1f} avg={r['avg_interval_ms']:5.2f}ms p50={r['p50_interval_ms']:5.2f} "
              f"p95={r['p95_interval_ms']:5.2f}ms p99={r['p99_interval_ms']:5.2f}ms max={r['max_interval_ms']:5.1f}ms "
              f"missed={r['missed_frames']} ({r['missed_frame_pct']:.1f}%) long={r['long_tasks']}")
    for k, v in latency.items():
        print(f"  latency {k}: avg={v['avg_ms']}ms p50={v['p50_ms']} p95={v['p95_ms']} max={v['max_ms']} n={v['count']}")
    for f in failures:
        print("  FAIL:", f)
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
