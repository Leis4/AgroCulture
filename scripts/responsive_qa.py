"""Адаптивный QA всех экранов на логических ширинах Android 320–480 px.

Проверяет:
1. отсутствие горизонтального переполнения документа;
2. отсутствие видимых элементов, выходящих за левую/правую границу экрана;
3. отсутствие обрезанного текста в заголовках, кнопках, метриках и строках;
4. размеры сенсорных целей нижней навигации (>= 44 px);
5. отсутствие JS-ошибок и переполнения при открытой экранной клавиатуре
   (уменьшенная высота viewport 360x420 с фокусом в поле ввода).

Отчёт: docs/reports/responsive_qa.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "responsive_qa.json"
PAGES = ["home", "fields", "analytics", "scenarios", "tasks", "drones",
         "reports", "formulas", "assistant", "settings", "more", "demo"]
WIDTHS = [320, 360, 390, 412, 480]

PROBE = """async (pages) => {
  const out = { pages: [], errors: [] };
  const visible = (el) => {
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const selector = '#screen h1,#screen h2,#screen h3,#screen p,#screen button,#screen label,#screen strong,#screen .taskrow,#screen .message,#screen .metric .label,#screen .metric small,#screen .result b,#screen td,#screen th';
  const inScroller = (el) => {
    for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
      const s = getComputedStyle(a);
      if ((s.overflowX === 'auto' || s.overflowX === 'scroll') && a.scrollWidth > a.clientWidth + 1) return true;
    }
    return false;
  };
  for (const p of pages) {
    go(p);
    await new Promise((r) => setTimeout(r, 40));
    const overflow = document.documentElement.scrollWidth - window.innerWidth;
    const screen = document.getElementById('screen');
    const offenders = [];
    for (const el of screen.querySelectorAll('*')) {
      if (!visible(el) || inScroller(el)) continue;
      const r = el.getBoundingClientRect();
      if (r.right > window.innerWidth + 1.5 || r.left < -1.5) {
        offenders.push({ tag: el.tagName, cls: String(el.className).slice(0, 40),
                         left: +r.left.toFixed(1), right: +r.right.toFixed(1),
                         text: (el.textContent || '').trim().slice(0, 30) });
      }
    }
    const clipped = [];
    for (const el of screen.querySelectorAll(selector)) {
      if (!visible(el)) continue;
      if (el.closest('.tablewrap') && getComputedStyle(el.closest('.tablewrap')).overflowX === 'auto') continue;
      if (el.scrollWidth > el.clientWidth + 2 && getComputedStyle(el).overflow !== 'auto' && !inScroller(el)) {
        clipped.push({ tag: el.tagName, cls: String(el.className).slice(0, 40),
                       sw: el.scrollWidth, cw: el.clientWidth,
                       text: (el.textContent || '').trim().slice(0, 30) });
      }
    }
    const tap = [...document.querySelectorAll('.bottomnav button')].map((b) => {
      const r = b.getBoundingClientRect();
      return { text: b.textContent.trim(), w: +r.width.toFixed(1), h: +r.height.toFixed(1) };
    });
    const smallTap = tap.filter((t) => t.h < 44 || t.w < 44);
    out.pages.push({ page: p, overflow_px: overflow,
                     offenders: offenders.slice(0, 6), clipped: clipped.slice(0, 6),
                     tap: tap.length, small_tap: smallTap });
    if (overflow > 1) out.errors.push(`${p}: document overflow ${overflow}px`);
    if (offenders.length) out.errors.push(`${p}: ${offenders.length} elements outside viewport`);
    if (clipped.length) out.errors.push(`${p}: ${clipped.length} clipped text elements`);
    if (smallTap.length) out.errors.push(`${p}: ${smallTap.length} small bottomnav targets`);
  }
  // Экранная клавиатура: уменьшенная высота и фокус в поле.
  go('assistant');
  await new Promise((r) => setTimeout(r, 30));
  const input = document.querySelector('#screen input[name=q]');
  if (input) input.focus();
  const kb = { innerHeight: window.innerHeight, active: document.activeElement && document.activeElement.name,
               overflow_px: document.documentElement.scrollWidth - window.innerWidth };
  out.keyboard = kb;
  if (kb.overflow_px > 1) out.errors.push(`keyboard: overflow ${kb.overflow_px}px`);
  return out;
}"""


def main() -> int:
    html = HTML.read_text(encoding="utf-8")
    report: dict = {"widths": {}, "result": "PASS", "errors": []}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width in WIDTHS:
            ctx = browser.new_context(viewport={"width": width, "height": 780},
                                      is_mobile=True, has_touch=True, device_scale_factor=2,
                                      reduced_motion="reduce")
            page = ctx.new_page()
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.set_content(html)
            page.wait_for_timeout(120)
            res = page.evaluate(PROBE, PAGES)
            res["js_errors"] = errs
            if errs:
                res["errors"].extend(errs)
            report["widths"][str(width)] = res
            report["errors"].extend(f"{width}px: {e}" for e in res["errors"])
            ctx.close()
        # Клавиатура: узкий и низкий экран.
        ctx = browser.new_context(viewport={"width": 360, "height": 420}, is_mobile=True,
                                  has_touch=True, device_scale_factor=2, reduced_motion="reduce")
        page = ctx.new_page()
        page.set_content(html)
        page.wait_for_timeout(100)
        kb = page.evaluate(PROBE, ["assistant"])
        report["keyboard_360x500"] = {"keyboard": kb.get("keyboard"), "errors": kb["errors"]}
        report["errors"].extend(f"keyboard: {e}" for e in kb["errors"])
        ctx.close()
        browser.close()
    report["result"] = "PASS" if not report["errors"] else "FAIL"
    for k, v in report["widths"].items():
        print(f"{k:>3}px pages={len(v['pages'])} overflow="
              f"{max(p['overflow_px'] for p in v['pages'])} "
              f"offenders={sum(len(p['offenders']) for p in v['pages'])} "
              f"clipped={sum(len(p['clipped']) for p in v['pages'])} "
              f"small_tap={sum(len(p['small_tap']) for p in v['pages'])}")
    print("RESPONSIVE QA:", report["result"])
    for e in report["errors"][:20]:
        print("  ERROR:", e)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
