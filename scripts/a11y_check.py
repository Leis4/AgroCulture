"""Базовая проверка доступности интерфейса Fiduce Agro (без внешних зависимостей).

Проверяет на всех 12 экранах (desktop и mobile):
- доступные имена видимых кнопок, полей ввода, ссылок;
- наличие aria-label/placeholder/связанного label у полей;
- alt у изображений (включая пустой alt для декоративных);
- отсутствие положительного tabindex;
- landmarks (main), язык html, meta viewport с width=device-width;
- у тостов role=status и aria-live=polite (динамическое создание);
- активный пункт мобильной навигации помечен aria-current="page" (ровно один),
  пункты бокового меню с .active также имеют aria-current="page" (0 или 1);
- фокус-ловушка модального окна (уже покрыта e2e, здесь дублируется базовая проверка).

Отчёт: docs/reports/a11y_check.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "a11y_check.json"
PAGES = ["home", "fields", "analytics", "scenarios", "tasks", "drones",
         "reports", "formulas", "assistant", "settings", "more", "demo"]

PROBE = """() => {
  const visible = (el) => {
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden') return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const name = (el) => (el.getAttribute('aria-label') || el.getAttribute('title') ||
    (el.labels && el.labels.length ? [...el.labels].map(l => l.textContent).join(' ') : '') ||
    el.textContent || '').trim();
  const root = document.getElementById('screen');
  const controls = [...root.querySelectorAll('button,[role=button],a[href],input,select,textarea')];
  const unnamed = controls.filter(el => visible(el) && !name(el) && !el.getAttribute('aria-labelledby'))
    .map(el => el.outerHTML.slice(0, 140));
  const imgNoAlt = [...document.querySelectorAll('img')].filter(el => !el.hasAttribute('alt'))
    .map(el => el.outerHTML.slice(0, 120));
  const positiveTab = [...document.querySelectorAll('[tabindex]')]
    .filter(el => parseInt(el.getAttribute('tabindex'), 10) > 0)
    .map(el => el.outerHTML.slice(0, 120));
  return {
    unnamed, imgNoAlt, positiveTab,
    lang: document.documentElement.lang,
    viewport: document.querySelector('meta[name=viewport]')?.content || '',
    main: !!document.querySelector('main'),
    h1: document.querySelectorAll('h1').length,
    inputs: controls.filter(el => ['INPUT','SELECT','TEXTAREA'].includes(el.tagName) && visible(el)).length,
    currentNav: [...document.querySelectorAll('#nav button[aria-current="page"]')].map(b => b.textContent.trim()),
    currentBottom: [...document.querySelectorAll('#bottomnav button[aria-current="page"]')].map(b => b.textContent.trim()),
    activeNav: document.querySelectorAll('#nav button.active').length,
    activeBottom: document.querySelectorAll('#bottomnav button.active').length
  };
}"""


def main() -> int:
    html = HTML.read_text(encoding="utf-8")
    report: dict = {"viewports": {}, "errors": [], "result": "PASS"}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for label, vp in [("desktop", {"width": 1440, "height": 1000}),
                          ("mobile", {"width": 390, "height": 844})]:
            ctx = browser.new_context(viewport=vp, reduced_motion="reduce",
                                      is_mobile=(label == "mobile"), has_touch=(label == "mobile"))
            page = ctx.new_page()
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.set_content(html)
            page.wait_for_timeout(120)
            rows = []
            for p in PAGES:
                page.evaluate("p => go(p)", p)
                page.wait_for_timeout(35)
                r = page.evaluate(PROBE)
                rows.append({"page": p, **r})
                for key in ("unnamed", "imgNoAlt", "positiveTab"):
                    if r[key]:
                        report["errors"].append(f"{label}/{p}: {key}={r[key][:2]}")
                if r["lang"] != "ru":
                    report["errors"].append(f"{label}/{p}: lang={r['lang']}")
                if "width=device-width" not in r["viewport"]:
                    report["errors"].append(f"{label}/{p}: viewport missing device-width")
                if not r["main"]:
                    report["errors"].append(f"{label}/{p}: no main landmark")
                if (len(r["currentNav"]) != r["activeNav"] or len(r["currentNav"]) > 1
                        or len(r["currentBottom"]) != 1 or r["activeBottom"] != 1):
                    report["errors"].append(
                        f"{label}/{p}: aria-current nav={r['currentNav']} active={r['activeNav']} "
                        f"bottom={r['currentBottom']}/{r['activeBottom']}")
            # Тост и модальное окно: доступные роли/имена.
            page.evaluate("p => go(p)", "home")
            dyn = page.evaluate("""async () => {
              toast('Проверка');
              const t = document.querySelector('.toast');
              const toastOk = !!t && t.getAttribute('role') === 'status' && t.getAttribute('aria-live') === 'polite';
              modal('<h3>Проверка доступности</h3><p>Текст</p>');
              await new Promise(r => setTimeout(r, 30));
              const ov = document.querySelector('.overlay');
              const dlg = ov && ov.querySelector('[role=dialog]');
              const modalOk = !!dlg && dlg.getAttribute('aria-modal') === 'true'
                && !!dlg.getAttribute('aria-label') && !!ov.querySelector('[aria-label]');
              const activeInDialog = !!dlg && dlg.contains(document.activeElement);
              closeModal(true);
              return {toastOk, modalOk, activeInDialog};
            }""")
            if not all(dyn.values()):
                report["errors"].append(f"{label}: dynamic a11y {dyn}")
            report["viewports"][label] = {"pages": rows, "dynamic": dyn, "js_errors": errs}
            report["errors"].extend(f"{label}: JS {e}" for e in errs)
            ctx.close()
        browser.close()
    report["result"] = "PASS" if not report["errors"] else "FAIL"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("A11Y CHECK:", report["result"], "pages:", len(PAGES) * 2)
    for e in report["errors"][:20]:
        print("  ERROR:", e)
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
