"""Нагрузочный бенчмарк интерфейса Fiduce Agro (Chromium/Playwright).

Проверяет 2 / 100 / 1 000 / 10 000 полей:
- пересчёт сводных показателей (total) в JS-резерве;
- переключение страниц (home, fields, analytics, scenarios, tasks, drones, reports);
- построение графика (chart);
- число DOM-узлов и размер состояния;
- отсутствие JS-ошибок и горизонтального переполнения.

Для каждого замера выполняется 3 прогона, в отчёт пишется медиана.
Отчёт: docs/reports/perf_ui.json. Код возврата 1 при ошибках/переполнении.
"""
from __future__ import annotations

import json
import pathlib
import statistics
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "perf_ui.json"
EXE = r"C:\Users\Sultan\AppData\Local\Chromium\Application\chrome.exe"
SIZES = [2, 100, 1000, 10000]
PAGES = ["home", "fields", "analytics", "scenarios", "tasks", "drones", "reports"]

JS = """(n) => {
  const base = state.fields[0];
  state.fields = Array.from({length: n}, (_, i) => Object.assign({}, base, {
    id: i + 1, name: 'Поле ' + (i + 1),
    crop: i % 2 ? 'Подсолнечник' : 'Пшеница',
    area: 50 + (i % 97)
  }));
  // Прогрев JIT на каждом размере.
  total(); render();
  const out = {n};
  let t = performance.now();
  const reps = n >= 1000 ? 20 : 100;
  for (let i = 0; i < reps; i++) total();
  out.total_ms = (performance.now() - t) / reps;

  const pages = {};
  for (const p of ['home', 'fields', 'analytics', 'scenarios', 'tasks', 'drones', 'reports']) {
    t = performance.now();
    go(p);
    document.body.offsetHeight;
    pages[p] = performance.now() - t;
  }
  out.pages_ms = pages;

  t = performance.now();
  chart();
  out.chart_ms = performance.now() - t;

  go('analytics');
  out.dom_nodes = document.querySelectorAll('*').length;
  out.overflow_px = Math.max(0, document.documentElement.scrollWidth - innerWidth);
  out.state_bytes = JSON.stringify(state).length;
  out.fields_note = (document.querySelector('#screen .note') || {}).textContent || '';
  return out;
}"""


def main() -> int:
    html = HTML.read_text(encoding="utf-8")
    report = {
        "engine": "Chromium + Playwright (браузерный HTML-предпросмотр, JS-резерв)",
        "viewport": {"desktop": "1440x1000", "mobile": "390x844"},
        "runs_per_point": 3,
        "sizes": {},
        "failures": [],
    }
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--disable-gpu"])
        for mode, w, h, mobile in [("desktop", 1440, 1000, False), ("mobile", 390, 844, True)]:
            mode_report = {}
            for n in SIZES:
                samples = []
                errors = []
                for _ in range(3):
                    ctx = browser.new_context(
                        viewport={"width": w, "height": h},
                        is_mobile=mobile,
                        has_touch=mobile,
                        reduced_motion="reduce",
                    )
                    page = ctx.new_page()
                    page.on("pageerror", lambda e, errs=errors: errs.append(str(e)))
                    page.set_content(html)
                    page.wait_for_timeout(120)
                    row = page.evaluate(JS, n)
                    # Проверка, что лимит отображения не ломает навигацию.
                    page.evaluate("() => { go('fields'); go('scenarios'); go('home'); }")
                    row["scroll_height"] = page.evaluate("document.documentElement.scrollHeight")
                    samples.append(row)
                    ctx.close()
                if errors:
                    report["failures"].append(f"{mode}/{n}: JS errors: {errors[:2]}")
                merged = {"n": n}
                merged["total_ms"] = round(statistics.median(s["total_ms"] for s in samples), 3)
                merged["pages_ms"] = {
                    p: round(statistics.median(s["pages_ms"][p] for s in samples), 2)
                    for p in PAGES
                }
                merged["max_page_ms"] = round(
                    max(statistics.median(s["pages_ms"][p] for s in samples) for p in PAGES), 2
                )
                merged["chart_ms"] = round(statistics.median(s["chart_ms"] for s in samples), 3)
                merged["dom_nodes"] = int(statistics.median(s["dom_nodes"] for s in samples))
                merged["state_bytes"] = int(statistics.median(s["state_bytes"] for s in samples))
                merged["overflow_px"] = max(s["overflow_px"] for s in samples)
                merged["scroll_height"] = int(statistics.median(s["scroll_height"] for s in samples))
                merged["samples"] = [
                    {
                        "total_ms": round(s["total_ms"], 3),
                        "pages_ms": {k: round(v, 2) for k, v in s["pages_ms"].items()},
                        "chart_ms": round(s["chart_ms"], 3),
                    }
                    for s in samples
                ]
                if merged["overflow_px"] > 0:
                    report["failures"].append(f"{mode}/{n}: overflow {merged['overflow_px']}px")
                mode_report[str(n)] = merged
                print(
                    f"{mode:7s} n={n:5d} total={merged['total_ms']:7.3f} ms "
                    f"max_page={merged['max_page_ms']:7.2f} ms "
                    f"chart={merged['chart_ms']:6.3f} ms nodes={merged['dom_nodes']} "
                    f"overflow={merged['overflow_px']}px"
                )
            report["sizes"][mode] = mode_report
        browser.close()
    report["result"] = "PASS" if not report["failures"] else "FAIL"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("UI PERF:", report["result"], "->", OUT.relative_to(ROOT))
    for f in report["failures"]:
        print("  FAIL:", f)
    return 0 if not report["failures"] else 1


if __name__ == "__main__":
    sys.exit(main())
