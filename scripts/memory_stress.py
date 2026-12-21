"""Проверка утечек DOM/памяти WebView-слоя при длительной работе.

Сценарий: 1000 переключений по 12 экранам (включая главную с баннером),
300 циклов открытия/закрытия модального окна, добавление/удаление задач.
После каждого контрольного отрезка принудительно вызывается GC (CDP), затем
фиксируются DOM nodes, JS heap, число работающих анимаций и toast-элементов.

Это измерение renderer-слоя Chromium/WebView, а не всего дерева процессов
WebView2 (нативные RSS/Private измеряются scripts/perf_native_system.py).

Отчёт: docs/reports/memory_stress.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "memory_stress.json"
PAGES = ["home", "fields", "analytics", "scenarios", "tasks", "drones",
         "reports", "formulas", "assistant", "settings", "more", "demo"]
CHECKPOINTS = [0, 200, 400, 600, 800, 1000]


def snapshot(page, cdp) -> dict:
    cdp.send("HeapProfiler.collectGarbage")
    return page.evaluate("""() => ({
      nodes: document.querySelectorAll('*').length,
      heap: performance.memory ? performance.memory.usedJSHeapSize : null,
      live_animations: document.getAnimations().filter(a => a.playState === 'running').length,
      toasts: document.querySelectorAll('.toast').length,
      dialogs: document.querySelectorAll('#dialog .overlay').length,
      hero_nodes: document.querySelectorAll('.hero').length
    })""")


def main() -> int:
    html = HTML.read_text(encoding="utf-8")
    report: dict = {"engine": "Chromium/Playwright, CDP HeapProfiler.collectGarbage",
                    "switches": 0, "snapshots": [], "errors": []}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-precise-memory-info",
                                           "--js-flags=--expose-gc"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = ctx.new_page()
        errs: list[str] = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(HTML.resolve().as_uri())
        page.wait_for_timeout(150)
        cdp = ctx.new_cdp_session(page)
        cdp.send("HeapProfiler.enable")
        cdp.send("Performance.enable")
        report["snapshots"].append({"switches": 0, "phase": "initial", **snapshot(page, cdp)})

        prev = 0
        for cp in CHECKPOINTS[1:]:
            n = cp - prev
            for _ in range(n // len(PAGES)):
                page.evaluate("""async (pages) => {
                  for (const p of pages) { go(p); await new Promise(r => setTimeout(r, 2)); }
                }""", PAGES)
            # Модалки и задачи: 60 циклов на каждые 200 переключений (300 всего).
            for _ in range(60):
                page.evaluate("modal('<p>stress</p>'); closeModal(true)")
            for _ in range(20):
                page.evaluate("""async () => {
                  addTask('stress task'); await commit();
                  const t = state.tasks[state.tasks.length - 1];
                  await deleteTask(t.id);
                }""")
            page.wait_for_timeout(120)
            report["switches"] = cp
            report["snapshots"].append({"switches": cp, "phase": "cycle", **snapshot(page, cdp)})
            prev = cp

        # Даём тостам (2.4 с) и коротким анимациям завершиться.
        page.wait_for_timeout(2700)
        report["snapshots"].append({"switches": 1000, "phase": "settled", **snapshot(page, cdp)})
        try:
            metrics = cdp.send("Performance.getMetrics")["metrics"]
            report["renderer_metrics"] = {m["name"]: m["value"] for m in metrics
                                           if m["name"] in ("JSHeapUsedSize", "JSHeapTotalSize",
                                                            "Nodes", "Documents", "LayoutCount",
                                                            "Listeners")}
        except Exception as exc:  # noqa: BLE001
            report["renderer_metrics_error"] = str(exc)
        report["js_errors"] = errs
        if errs:
            report["errors"].extend(errs)
        ctx.close()
        browser.close()

    snaps = report["snapshots"]
    settled = [s for s in snaps if s.get("phase") == "settled"]
    final = settled[-1] if settled else snaps[-1]
    initial = snaps[0]
    mid = next(s for s in snaps if s["switches"] == 200 and s.get("phase") == "cycle")
    report["delta_200_to_1000"] = {
        "nodes": final["nodes"] - mid["nodes"],
        "heap_bytes": (final["heap"] - mid["heap"]) if final["heap"] and mid["heap"] else None,
    }
    # После GC нет устойчивого роста: ±400 DOM-узлов и ±1.5 МБ heap.
    d = report["delta_200_to_1000"]
    ok = (abs(d["nodes"]) <= 400
          and (d["heap_bytes"] is None or d["heap_bytes"] <= 1_500_000)
          and final["live_animations"] == 0 and final["toasts"] <= 1
          and final["dialogs"] == 0)
    if not ok:
        report["errors"].append(f"memory growth after warmup: {d}")
    report["result"] = "PASS" if not report["errors"] else "FAIL"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    for s in snaps:
        print(f"switches={s['switches']:>4} nodes={s['nodes']:>4} "
              f"heap={((s['heap'] or 0) / 1048576):6.2f} MB anims={s['live_animations']} "
              f"toasts={s['toasts']} dialogs={s['dialogs']}")
    print("delta 200→1000:", d)
    print("MEMORY STRESS:", report["result"])
    for e in report["errors"]:
        print("  ERROR:", e)
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
