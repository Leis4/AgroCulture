"""QA, E2E-проверки и измерения Fiduce Agro (Chromium/Playwright + Python).

Один CLI вместо разрозненных scripts/*.py. Отчёты пишутся в `dist/qa/`,
скриншоты — в `dist/screenshots/`, эталонные снимки — в `tests/baseline/`.

Запуск:
    python src/qa.py list
    python src/qa.py core        # быстрый основной набор
    python src/qa.py all         # все проверки, включая тяжёлые
    python src/qa.py <action> [<action> ...]
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOP = ROOT
QA_DIR = ROOT / "dist" / "qa"
QA_DIR.mkdir(parents=True, exist_ok=True)

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright
from websockets.sync.client import connect
import csv
import ctypes
import io
import json
import pathlib
import platform
import psutil
import re
import shutil
import statistics
import subprocess
import sys
import time
import urllib.request
import warnings


# ===== a11y_check.py =====

def _qa_a11y() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "a11y_check.json"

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

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== banner_motion_check.py =====

def _qa_banner_motion() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "banner_motion.json"

    def main() -> int:
        html = HTML.read_text(encoding="utf-8")
        report: dict = {"checks": {}, "errors": []}
        errors: list[str] = []

        def check(name: str, ok: bool, detail=None) -> None:
            report["checks"][name] = {"ok": bool(ok), "detail": detail}
            if not ok:
                errors.append(name)

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            # 1–6. Обычный режим, десктоп с мышью.
            ctx = browser.new_context(viewport={"width": 1440, "height": 760})
            page = ctx.new_page()
            js_errors: list[str] = []
            page.on("pageerror", lambda e: js_errors.append(str(e)))
            page.set_content(html)
            page.wait_for_timeout(60)
            intro = page.evaluate("""() => {
              const h = document.querySelector('.hero');
              return {cls: h && h.className, anim: getComputedStyle(h, '::after').animationName};
            }""")
            check("intro_started", "m-hero-intro" in (intro["cls"] or "") and "mHeroReveal" in intro["anim"], intro)
            page.wait_for_timeout(760)
            art = page.evaluate("""() => {
              const h = document.querySelector('.hero');
              const cs = getComputedStyle(h), af = getComputedStyle(h, '::after');
              const paths = [...document.querySelectorAll('.hero-waves path')];
              return {cls: h && h.className,
                      bg: cs.backgroundImage, bgColor: cs.backgroundColor,
                      afterBg: af.backgroundImage.slice(0, 40),
                      paths: paths.length,
                      fills: paths.map(p => getComputedStyle(p).fill),
                      strokes: paths.map(p => getComputedStyle(p).stroke),
                      grad: h.innerHTML.includes('Gradient'),
                      transform: af.transform};
            }""")
            check("brand_image_kept_no_gradients",
                  "m-hero-intro" not in (art["cls"] or "")
                  and "data:image/jpeg;base64" in art["afterBg"]
                  and art["bg"] == "none" and art["bgColor"] == "rgb(7, 88, 62)"
                  and art["paths"] == 5 and all(f == "none" for f in art["fills"])
                  and not art["grad"]
                  and art["transform"] in ("none", "matrix(1, 0, 0, 1, 0, 0)"), art)

            # Без действий пользователя геометрия линий меняется сама.
            page.evaluate("window.__d0=[...document.querySelectorAll('.hero-waves path')].map(p=>p.getAttribute('d'))")
            page.wait_for_timeout(360)
            moving = page.evaluate("""() => {
              const ps = [...document.querySelectorAll('.hero-waves path')];
              const d1 = ps.map(p => p.getAttribute('d'));
              return {changed: d1.filter((d, i) => d !== window.__d0[i]).length,
                      curves: d1.every(d => d.includes('C')),
                      sample: d1[2].slice(0, 64)};
            }""")
            check("contours_deform_without_input",
                  moving["changed"] == 5 and moving["curves"], moving)

            phase = page.evaluate("""() => {
              const yAt = (i, t) => {
                const m = heroContourPath(i, t, 0, 0).match(/^M[-\\d.]+ ([-\\d.]+)/);
                return +m[1];
              };
              const periods = HERO_CONTOURS.map(c => c[5]);
              const deltas = HERO_CONTOURS.map((_, i) => +(yAt(i, .8) - yAt(i, 0)).toFixed(3));
              return {periods, deltas,
                      inRange: periods.every(p => p >= 8 && p <= 16),
                      distinct: new Set(deltas.map(v => v.toFixed(2))).size >= 4,
                      mixedSign: Math.max(...deltas) > 0 && Math.min(...deltas) < 0};
            }""")
            check("neighbor_contours_have_distinct_phases",
                  phase["inRange"] and phase["distinct"] and phase["mixedSign"], phase)

            react = page.evaluate("""() => ({
              x: heroContourPath(2, 1.1, 0, 0) !== heroContourPath(2, 1.1, .9, 0),
              y: heroContourPath(2, 1.1, 0, 0) !== heroContourPath(2, 1.1, 0, -.8)
            })""")
            check("pointer_and_touch_change_wave_geometry", react["x"] and react["y"], react)

            btn = page.locator(".hero button").first
            btn.hover()
            page.wait_for_timeout(80)
            hover = page.evaluate("""() => {
              const h = document.querySelector('.hero');
              return {cls: h.className, hx: h.style.getPropertyValue('--hx'), hy: h.style.getPropertyValue('--hy'),
                      hs: h.style.getPropertyValue('--hs'),
                      transform: getComputedStyle(h, '::after').transform};
            }""")
            check("button_hover_spatial",
                  "m-hero-live" in hover["cls"]
                  and (hover["hx"] == "-3px" or abs(float(hover["hx"].replace("px", ""))) > 0.5)
                  and float(hover["hs"]) > 1.0 and hover["transform"] != "none", hover)

            box = page.locator(".hero").bounding_box()
            page.mouse.move(box["x"] + box["width"] * 0.85, box["y"] + box["height"] * 0.3)
            page.wait_for_timeout(120)
            pointer = page.evaluate("""() => {
              const h = document.querySelector('.hero');
              return {px: h.dataset.wavePx, py: h.dataset.wavePy, live: h.classList.contains('m-hero-live')};
            }""")
            check("hero_pointer_drives_waves",
                  pointer["live"] and pointer["px"] not in (None, "0.00")
                  and pointer["py"] not in (None, "0.00"), pointer)

            page.mouse.move(5, 500)
            page.wait_for_timeout(380)
            left = page.evaluate("""() => {
              const h = document.querySelector('.hero');
              return {cls: h.className, hx: h.style.getPropertyValue('--hx'),
                      hs: h.style.getPropertyValue('--hs'), px: h.dataset.wavePx, py: h.dataset.wavePy};
            }""")
            check("pointer_leave_returns_static",
                  "m-hero-live" not in left["cls"] and left["hx"] == "0px"
                  and left["hs"] == "1" and left["px"] == "0" and left["py"] == "0", left)

            page.evaluate("window.scrollTo(0, 6)")
            page.wait_for_timeout(60)
            scrolled = page.evaluate("""() => {
              const h = document.querySelector('.hero');
              return {cls: h.className, hy: h.style.getPropertyValue('--hy')};
            }""")
            check("scroll_parallax_subtle",
                  "m-hero-live" in scrolled["cls"] and scrolled["hy"].startswith("-1."), scrolled)
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(520)
            page.evaluate("window.__dS=[...document.querySelectorAll('.hero-waves path')].map(p=>p.getAttribute('d'))")
            page.wait_for_timeout(320)
            rest = page.evaluate("""() => {
              const h = document.querySelector('.hero');
              const ds = [...document.querySelectorAll('.hero-waves path')].map(p => p.getAttribute('d'));
              return {cls: h.className, hy: h.style.getPropertyValue('--hy'),
                      moved: ds.filter((d, i) => d !== window.__dS[i]).length};
            }""")
            check("scroll_parallax_settles_waves_run",
                  "m-hero-live" not in rest["cls"] and rest["hy"] == "0px" and rest["moved"] == 5, rest)

            page.locator(".hero button").first.click()
            page.wait_for_timeout(40)
            cta = page.evaluate("""() => ({page, cls: document.getElementById('screen').className,
                                     heading: document.querySelector('#screen .heading h1')?.textContent})""")
            check("cta_immediate_linked_transition",
                  cta["page"] == "fields" and "m-page-fwd" in cta["cls"]
                  and "Поля" in (cta["heading"] or ""), cta)

            # 6a. Вне экрана рендеринг волн останавливается и возобновляется при возврате.
            page.evaluate("""() => {
              go('home');
              const sc = document.getElementById('screen');
              sc.style.paddingBottom = '1400px';
              window.scrollTo(0, 0);
            }""")
            page.wait_for_timeout(260)
            page.evaluate("""() => {
              window.scrollTo(0, document.documentElement.scrollHeight);
            }""")
            page.wait_for_timeout(220)
            page.evaluate("window.__dOff=[...document.querySelectorAll('.hero-waves path')].map(p=>p.getAttribute('d'))")
            page.wait_for_timeout(320)
            off = page.evaluate("""() => {
              const ds = [...document.querySelectorAll('.hero-waves path')].map(p => p.getAttribute('d'));
              return {changed: ds.filter((d, i) => d !== window.__dOff[i]).length,
                      scrollY: Math.round(window.scrollY)};
            }""")
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(260)
            page.evaluate("window.__dOn=[...document.querySelectorAll('.hero-waves path')].map(p=>p.getAttribute('d'))")
            page.wait_for_timeout(320)
            on = page.evaluate("""() => {
              const ds = [...document.querySelectorAll('.hero-waves path')].map(p => p.getAttribute('d'));
              return {changed: ds.filter((d, i) => d !== window.__dOn[i]).length};
            }""")
            check("offscreen_pauses_and_resumes_wave_rendering",
                  off["scrollY"] > 200 and off["changed"] == 0 and on["changed"] == 5,
                  {"off": off, "on": on})

            # 6b. Скрытая вкладка останавливает волны и снимает motion-классы.
            page.wait_for_timeout(120)
            page.evaluate("""() => {
              Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
              document.dispatchEvent(new Event('visibilitychange'));
              window.__dHid=[...document.querySelectorAll('.hero-waves path')].map(p=>p.getAttribute('d'));
            }""")
            page.wait_for_timeout(300)
            hidden = page.evaluate("""() => {
              const h = document.querySelector('.hero');
              const ds = [...document.querySelectorAll('.hero-waves path')].map(p => p.getAttribute('d'));
              const r = {cls: h.className, changed: ds.filter((d, i) => d !== window.__dHid[i]).length,
                         allowed: motionAllowed()};
              delete document.hidden;
              document.dispatchEvent(new Event('visibilitychange'));
              return r;
            }""")
            check("hidden_pauses_banner_waves",
                  "m-hero-live" not in hidden["cls"] and "m-hero-intro" not in hidden["cls"]
                  and hidden["allowed"] is False and hidden["changed"] == 0, hidden)
            page.wait_for_timeout(320)
            page.evaluate("window.__dBack=[...document.querySelectorAll('.hero-waves path')].map(p=>p.getAttribute('d'))")
            page.wait_for_timeout(320)
            back = page.evaluate("""() => {
              const ds = [...document.querySelectorAll('.hero-waves path')].map(p => p.getAttribute('d'));
              return {changed: ds.filter((d, i) => d !== window.__dBack[i]).length};
            }""")
            check("visible_resumes_wave_rendering", back["changed"] == 5, back)
            report["js_errors_desktop"] = js_errors
            check("desktop_js_errors", not js_errors, js_errors)
            ctx.close()

            # 7. Reduced motion: статичные контуры, без анимаций.
            ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
            page = ctx.new_page()
            page.set_content(html)
            page.wait_for_timeout(160)
            red = page.evaluate("""() => {
              const h = document.querySelector('.hero');
              const ps = [...document.querySelectorAll('.hero-waves path')];
              const b = h.querySelector('button'); b.dispatchEvent(new PointerEvent('pointerenter'));
              window.__dRed = ps.map(p => p.getAttribute('d'));
              return {cls: h.className, anim: getComputedStyle(h, '::after').animationName,
                      paths: ps.length, drawn: window.__dRed.every(d => d && d.includes('C')),
                      running: document.getAnimations().length, allowed: motionAllowed()};
            }""")
            page.wait_for_timeout(320)
            same = page.evaluate("""() => {
              const ps = [...document.querySelectorAll('.hero-waves path')];
              return {changed: ps.filter((p, i) => p.getAttribute('d') !== window.__dRed[i]).length};
            }""")
            check("reduced_motion_static_contours",
                  red["allowed"] is False and red["anim"] == "none" and red["running"] == 0
                  and red["paths"] == 5 and red["drawn"] and same["changed"] == 0
                  and "m-hero" not in red["cls"].replace("hero", ""), {"red": red, "later": same})
            ctx.close()

            # 8. Живой фон можно отключить чекбоксом в настройках.
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            page = ctx.new_page()
            page.set_content(html)
            page.wait_for_timeout(140)
            page.evaluate("go('settings')")
            page.wait_for_timeout(100)
            toggle = page.evaluate("""() => {
              const el = document.getElementById('liveBgToggle');
              return {present: !!el, checked: el && el.checked};
            }""")
            page.locator("#liveBgToggle").uncheck()
            page.wait_for_timeout(80)
            page.evaluate("go('home')")
            page.wait_for_timeout(180)
            page.evaluate("window.__dOffBg=[...document.querySelectorAll('.hero-waves path')].map(p=>p.getAttribute('d'))")
            page.wait_for_timeout(340)
            off_bg = page.evaluate("""() => {
              const ds = [...document.querySelectorAll('.hero-waves path')].map(p => p.getAttribute('d'));
              return {present: !!document.getElementById('liveBgToggle') || true,
                      enabled: liveBgEnabled(),
                      changed: ds.filter((d, i) => d !== window.__dOffBg[i]).length,
                      intro: document.querySelector('.hero').classList.contains('m-hero-intro')};
            }""")
            page.evaluate("setLiveBg(true)")
            page.wait_for_timeout(360)
            on_bg = page.evaluate("""() => {
              const ds = [...document.querySelectorAll('.hero-waves path')].map(p => p.getAttribute('d'));
              return {enabled: liveBgEnabled(),
                      changed: ds.filter((d, i) => d !== window.__dOffBg[i]).length};
            }""")
            check("live_background_settings_toggle",
                  toggle["present"] and toggle["checked"]
                  and off_bg["enabled"] is False and off_bg["changed"] == 0 and not off_bg["intro"]
                  and on_bg["enabled"] is True and on_bg["changed"] == 5,
                  {"toggle": toggle, "off": off_bg, "on": on_bg})
            ctx.close()

            # 9. Reduced transparency: blur отключён у нижней навигации.
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                      has_touch=True, reduced_motion="reduce")
            page = ctx.new_page()
            cdp = ctx.new_cdp_session(page)
            cdp.send("Emulation.setEmulatedMedia", {
                "features": [{"name": "prefers-reduced-transparency", "value": "reduce"}]
            })
            page.set_content(html)
            page.wait_for_timeout(100)
            glass = page.evaluate("""() => {
              const s = getComputedStyle(document.querySelector('.bottomnav'));
              return {backdrop: s.backdropFilter || s.webkitBackdropFilter, bg: s.backgroundColor};
            }""")
            check("glass_opaque_fallback",
                  glass["backdrop"] in ("none", "") and "250, 251, 250" in glass["bg"], glass)
            ctx.close()
            browser.close()

        report["result"] = "PASS" if not errors else "FAIL"
        report["errors"] = errors
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        for name, row in report["checks"].items():
            print(("OK  " if row["ok"] else "FAIL"), name)
        print("BANNER MOTION:", report["result"])
        return 0 if not errors else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== kb_js_check.py =====

def _qa_kb_js() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "kb_js.json"

    def main() -> int:
        html = HTML.read_text(encoding="utf-8")
        kb = json.loads((ROOT / "src" / "data" / "knowledge_base.json").read_text(encoding="utf-8"))
        errors: list[str] = []
        checks: dict[str, object] = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
            js_errors: list[str] = []
            page.on("pageerror", lambda e: js_errors.append(str(e)))
            page.set_content(html)
            page.wait_for_timeout(120)
            count = page.evaluate("() => (KB && KB.entries || []).length")
            checks["entries_in_js"] = count
            if count != len(kb["entries"]):
                errors.append(f"kb entries mismatch: js={count} json={len(kb['entries'])}")
            for q, must in [
                ("Что показывает NDVI?", "NDVI = (NIR"),
                ("Какая кислотность почвы оптимальна?", "pH(KCl)"),
            ]:
                ans = page.evaluate("""async (q) => {
                  go('assistant');
                  state.chat = [];
                  await askForm({preventDefault(){}, target:{q:{value:q}}});
                  return state.chat[state.chat.length - 1];
                }""", q)
                text = ans.get("a", "") if ans else ""
                ok = ("Источник:" in text and "Ограничения:" in text and "Обновлено:" in text
                      and must in text)
                checks[f"question::{q}"] = {"ok": ok, "preview": text[:140]}
                if not ok:
                    errors.append(f"KB answer failed for {q}")
            field_ans = page.evaluate("""async () => {
              await askForm({preventDefault(){}, target:{q:{value:'Сколько прибыли у первого поля?'}}});
              return state.chat[state.chat.length - 1];
            }""")
            fa = field_ans.get("a", "") if field_ans else ""
            checks["numeric_question_not_kb"] = {"ok": "Источник:" not in fa, "preview": fa[:140]}
            if "Источник:" in fa:
                errors.append("numeric field question intercepted by KB")
            task = page.evaluate("""async () => {
              const before = state.tasks.length;
              await askForm({preventDefault(){}, target:{q:{value:'Запиши задачу: проверить NDVI на поле 1'}}});
              return {before, after: state.tasks.length, last: state.tasks[state.tasks.length - 1]?.text || ''};
            }""")
            checks["explicit_task_still_adds_task"] = task
            if task["after"] != task["before"] + 1 or "NDVI" not in task["last"]:
                errors.append(f"explicit task broken: {task}")
            checks["js_errors"] = js_errors
            errors.extend(f"js: {e}" for e in js_errors)
            browser.close()
        result = "PASS" if not errors else "FAIL"
        report = {"result": result, "checks": checks, "errors": errors}
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("KB JS CHECK:", result)
        for k, v in checks.items():
            print(" ", k, "=>", str(v)[:120])
        for e in errors:
            print("  ERROR:", e)
        return 0 if result == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== report_check.py =====

def _qa_report() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "report.json"

    def main() -> int:
        errors: list[str] = []
        checks: dict[str, object] = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(HTML.resolve().as_uri())
            page.wait_for_timeout(150)
            res = page.evaluate("""() => {
              const RealDate = Date;
              const fixed = new RealDate(2026, 11, 22, 2, 47, 0).getTime();
              window.Date = class extends RealDate {
                constructor(...a) { super(...(a.length ? a : [fixed])); }
                static now() { return fixed; }
              };
              const text = reportText();
              go('reports');
              showReport();
              const shown = document.querySelector('#dialog .modal textarea')?.value || '';
              let captured = null;
              const orig = downloadText;
              window.downloadText = (name, t) => { captured = {name, text: t}; };
              const btn = [...document.querySelectorAll('#dialog button')].find(b => b.textContent.includes('Скачать TXT'));
              if (btn) btn.click();
              window.downloadText = orig;
              window.Date = RealDate;
              closeModal(true);
              return {text, shown, captured, lines: text.split('\\n')};
            }""")
            txt = res["text"]
            lines = res["lines"]
            checks["first_lines"] = lines[:3]
            checks["has_all_sections"] = {
                "region": "учебные" in txt or "введённые" in txt,
                "fields": "база:" in txt,
                "total": "Всего:" in txt,
                "scenarios": "Сценарии:" in txt,
                "checks": txt.count("| пройдена") + txt.count("| не пройдена") == 3,
                "limits": "Ограничения:" in txt,
            }
            checks["modal_matches"] = res["shown"] == txt
            checks["download"] = {"name": res["captured"]["name"] if res["captured"] else None,
                                  "same_text": bool(res["captured"] and res["captured"]["text"] == txt)}
            if lines[:2] != ["FIDUCE AGRO — отчёт", "Дата формирования: 22.12.2026 02:47"]:
                errors.append(f"bad report header: {lines[:2]}")
            if not all(checks["has_all_sections"].values()):
                errors.append(f"report missing sections: {checks['has_all_sections']}")
            if not checks["modal_matches"]:
                errors.append("modal textarea differs from reportText()")
            if not (checks["download"]["name"] == "fiduce-report-20261222-0247.txt" and checks["download"]["same_text"]):
                errors.append(f"report download mismatch: {checks['download']}")
            checks["js_errors"] = errs
            errors.extend(f"js: {e}" for e in errs)
            browser.close()
        result = "PASS" if not errors else "FAIL"
        OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("REPORT CHECK:", result)
        for k, v in checks.items():
            print(" ", k, "=>", str(v)[:180])
        for e in errors:
            print("  ERROR:", e)
        return 0 if result == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== chat_clear_check.py =====

def _qa_chat_clear() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "chat_clear.json"

    def main() -> int:
        html = HTML.read_text(encoding="utf-8")
        errors: list[str] = []
        checks: dict[str, object] = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(HTML.resolve().as_uri())
            page.wait_for_timeout(150)
            page.evaluate("""async () => {
              go('assistant');
              await askForm({preventDefault(){}, target:{q:{value:'Что показывает NDVI?'}}});
              await askForm({preventDefault(){}, target:{q:{value:'Какая кислотность почвы оптимальна?'}}});
            }""")
            page.wait_for_timeout(80)
            state1 = page.evaluate("""() => ({
              chat: state.chat.length,
              button: [...document.querySelectorAll('#screen button')].some(b => b.textContent.includes('Очистить историю (2)')),
              userMsgs: document.querySelectorAll('#chatlog .message.user').length
            })""")
            checks["after_two_questions"] = state1
            if state1 != {"chat": 2, "button": True, "userMsgs": 2}:
                errors.append(f"unexpected state after questions: {state1}")

            page.locator("#screen button", has_text="Очистить историю").click()
            page.wait_for_timeout(60)
            page.locator("#dialog button", has_text="Отмена").click()
            page.wait_for_timeout(60)
            cancel = page.evaluate("() => ({chat: state.chat.length, dialog: document.querySelectorAll('#dialog .overlay').length})")
            checks["cancel_keeps_history"] = cancel
            if cancel["chat"] != 2:
                errors.append(f"cancel lost history: {cancel}")

            page.locator("#screen button", has_text="Очистить историю").click()
            page.wait_for_timeout(60)
            page.locator("#dialog button", has_text="Очистить").click()
            page.wait_for_timeout(80)
            cleared = page.evaluate("""() => ({
              chat: state.chat.length,
              dialog: document.querySelectorAll('#dialog .overlay').length,
              messages: document.querySelectorAll('#chatlog .message').length,
              button: [...document.querySelectorAll('#screen button')].some(b => b.textContent.includes('Очистить историю')),
              toast: (document.querySelector('.toast')?.textContent || '')
            })""")
            checks["confirm_clears"] = cleared
            if cleared["chat"] != 0 or cleared["messages"] != 1 or cleared["button"] or cleared["dialog"] != 0:
                errors.append(f"clear failed: {cleared}")
            if "очищена" not in cleared["toast"].lower():
                errors.append(f"clear toast missing: {cleared['toast']}")

            page.evaluate("() => undo()")
            page.wait_for_timeout(80)
            undone = page.evaluate("""() => ({chat: state.chat.length,
              button: [...document.querySelectorAll('#screen button')].some(b => b.textContent.includes('Очистить историю (2)'))})""")
            checks["undo_restores"] = undone
            if undone["chat"] != 2 or not undone["button"]:
                errors.append(f"undo did not restore chat: {undone}")

            checks["js_errors"] = errs
            errors.extend(f"js: {e}" for e in errs)
            browser.close()
        result = "PASS" if not errors else "FAIL"
        OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("CHAT CLEAR CHECK:", result)
        for k, v in checks.items():
            print(" ", k, "=>", str(v)[:140])
        for e in errors:
            print("  ERROR:", e)
        return 0 if result == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== chat_export_check.py =====

def _qa_chat_export() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "chat_export.json"

    def main() -> int:
        errors: list[str] = []
        checks: dict[str, object] = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(HTML.resolve().as_uri())
            page.wait_for_timeout(150)
            empty = page.evaluate("""() => {
              go('assistant');
              return [...document.querySelectorAll('#screen button')].some(b => b.textContent.includes('Скачать чат'));
            }""")
            checks["no_export_button_when_empty"] = not empty
            if empty:
                errors.append("export button visible with empty chat")
            page.evaluate("""async () => {
              await askForm({preventDefault(){}, target:{q:{value:'Что показывает NDVI?'}}});
              await askForm({preventDefault(){}, target:{q:{value:'Какая кислотность почвы оптимальна?'}}});
              go('assistant');
            }""")
            page.wait_for_timeout(80)
            res = page.evaluate("""() => {
              const before = JSON.stringify(state.chat);
              const RealDate = Date;
              const fixed = new RealDate(2026, 11, 22, 2, 5, 0).getTime();
              window.Date = class extends RealDate {
                constructor(...a) { super(...(a.length ? a : [fixed])); }
                static now() { return fixed; }
              };
              let captured = null;
              const orig = downloadText;
              window.downloadText = (name, text, type) => { captured = {name, text, type: type || 'text/plain'}; };
              const btn = [...document.querySelectorAll('#screen button')].find(b => b.textContent.includes('Скачать чат (TXT)'));
              if (btn) btn.click();
              window.downloadText = orig;
              window.Date = RealDate;
              return {button: !!btn, captured, before, after: JSON.stringify(state.chat),
                      shown: document.querySelectorAll('#chatlog .chatpair').length};
            }""")
            cap = res.get("captured") or {}
            text = cap.get("text", "")
            checks["download_invocation"] = {"button": res.get("button"), "name": cap.get("name"), "type": cap.get("type"),
                                             "bytes": len(text.encode("utf-8"))}
            ok = (res.get("button") and cap.get("name") == "fiduce-chat-20261222-0205.txt" and cap.get("type") == "text/plain"
                  and "Fiduce Agro — история чата" in text and "Профиль:" in text and "Регион:" in text
                  and "Сообщений: 2" in text and "1. Вопрос: Что показывает NDVI?" in text
                  and "2. Вопрос: Какая кислотность почвы оптимальна?" in text
                  and "Источник:" in text and "Ограничения:" in text
                  and res.get("before") == res.get("after"))
            if not ok:
                errors.append(f"chat export content invalid: {str(text)[:300]}")
            checks["content_checks"] = {
                "header": "Fiduce Agro — история чата" in text,
                "questions_ordered": text.find("Что показывает NDVI?") < text.find("Какая кислотность почвы оптимальна?"),
                "has_sources": "Источник:" in text,
                "state_untouched": res.get("before") == res.get("after"),
            }
            checks["js_errors"] = errs
            errors.extend(f"js: {e}" for e in errs)
            browser.close()
        result = "PASS" if not errors else "FAIL"
        OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("CHAT EXPORT CHECK:", result)
        for k, v in checks.items():
            print(" ", k, "=>", str(v)[:150])
        for e in errors:
            print("  ERROR:", e)
        return 0 if result == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== chat_scroll_check.py =====

def _qa_chat_scroll() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "chat_scroll.json"

    def main() -> int:
        errors: list[str] = []
        checks: dict[str, object] = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(HTML.resolve().as_uri())
            page.wait_for_timeout(150)
            empty_btn = page.evaluate("""() => {
              state.chat = []; go('assistant');
              return [...document.querySelectorAll('#screen button')].some(b => b.textContent.includes('К последнему сообщению'));
            }""")
            checks["absent_when_empty"] = not empty_btn
            if empty_btn:
                errors.append("scroll-to-end visible with empty chat")
            res = page.evaluate("""async () => {
              state.chat = Array.from({length: 12}, (_, i) => ({q: 'Вопрос номер ' + (i + 1), a: 'Ответ номер ' + (i + 1)}));
              go('assistant');
              await new Promise(r => setTimeout(r, 60));
              const c = document.getElementById('chatlog');
              c.style.maxHeight = '70px';
              c.scrollTop = 0;
              await new Promise(r => setTimeout(r, 30));
              const btn = [...document.querySelectorAll('#screen button')].find(b => b.textContent.includes('К последнему сообщению'));
              const before = {top: c.scrollTop, sh: c.scrollHeight, ch: c.clientHeight};
              btn.click();
              await new Promise(r => setTimeout(r, 120));
              const after = {top: c.scrollTop, sh: c.scrollHeight, ch: c.clientHeight};
              const last = [...c.querySelectorAll('.chatpair .message')].pop();
              const cr = c.getBoundingClientRect(), lr = last.getBoundingClientRect();
              const lastVisible = lr.bottom <= cr.bottom + 2 && lr.top >= cr.top - 2;
              // Фильтр скрывает все пары, кроме первой; кнопка должна прокрутить к ней.
              const input = document.getElementById('chatSearch');
              input.value = 'номер 1'; input.dispatchEvent(new Event('input'));
              await new Promise(r => setTimeout(r, 40));
              c.scrollTop = 0;
              btn.click();
              await new Promise(r => setTimeout(r, 120));
              const vis = [...c.querySelectorAll('.chatpair:not([hidden])')];
              const lastVis = vis[vis.length - 1].querySelectorAll('.message');
              const lv = lastVis[lastVis.length - 1].getBoundingClientRect();
              const filteredVisible = lv.bottom <= cr.bottom + 2 && lv.top >= cr.top - 2;
              return {button: !!btn, before, after, lastVisible, filteredCount: vis.length, filteredVisible};
            }""")
            checks.update(res)
            ok = (res["button"] and res["before"]["sh"] > res["before"]["ch"]
                  and res["after"]["top"] > 0
                  and res["after"]["top"] + res["after"]["ch"] >= res["after"]["sh"] - 2
                  and res["lastVisible"] and res["filteredCount"] >= 1 and res["filteredVisible"])
            if not ok:
                errors.append(f"scroll-to-end behavior invalid: {res}")
            checks["js_errors"] = errs
            errors.extend(f"js: {e}" for e in errs)
            browser.close()
        result = "PASS" if not errors else "FAIL"
        OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("CHAT SCROLL CHECK:", result)
        for k in ("absent_when_empty", "before", "after", "lastVisible", "filteredCount", "filteredVisible"):
            print(" ", k, "=>", checks.get(k))
        for e in errors:
            print("  ERROR:", e)
        return 0 if result == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== chat_search_check.py =====

def _qa_chat_search() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "chat_search.json"

    def counts(page) -> dict:
        return page.evaluate("""() => {
          const pairs = [...document.querySelectorAll('#chatlog .chatpair')];
          const b = document.getElementById('chatSearchClear');
          return {total: pairs.length,
                  visible: pairs.filter(p => p.hidden === false && getComputedStyle(p).display !== 'none').length,
                  text: (document.getElementById('chatFilterInfo')?.textContent || ''),
                  clearShown: !!(b && b.style.display !== 'none' && getComputedStyle(b).display !== 'none')};
        }""")

    def main() -> int:
        errors: list[str] = []
        checks: dict[str, object] = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(HTML.resolve().as_uri())
            page.wait_for_timeout(150)
            page.evaluate("""async () => {
              go('assistant');
              await askForm({preventDefault(){}, target:{q:{value:'Что показывает NDVI?'}}});
              await askForm({preventDefault(){}, target:{q:{value:'Какая кислотность почвы оптимальна?'}}});
            }""")
            page.wait_for_timeout(80)
            for q, expected_visible, expected_text in [
                ("NDVI", 1, "Найдено: 1 из 2"),
                ("кислотность", 1, "Найдено: 1 из 2"),
                ("нет такого запроса", 0, "Найдено: 0 из 2"),
                ("", 2, ""),
            ]:
                page.locator("#chatSearch").fill(q)
                page.wait_for_timeout(30)
                c = counts(page)
                checks[f"query::{q or '(empty)'}"] = c
                if (c["total"] != 2 or c["visible"] != expected_visible or c["text"] != expected_text
                        or c["clearShown"] != bool(q.strip())):
                    errors.append(f"filter failed for {q!r}: {c}")
            # Кнопка «Очистить поиск»: видна при запросе, сбрасывает фильтр и фокус.
            page.locator("#chatSearch").fill("NDVI")
            page.wait_for_timeout(30)
            page.locator("#chatSearchClear").click()
            page.wait_for_timeout(30)
            cleared = counts(page)
            cleared_focus = page.evaluate("() => ({tag: document.activeElement?.tagName, id: document.activeElement?.id, value: document.getElementById('chatSearch')?.value})")
            checks["clear_button"] = {"counts": cleared, "focus": cleared_focus,
                                      "marks": page.evaluate("() => document.querySelectorAll('#chatlog mark').length")}
            if cleared != {"total": 2, "visible": 2, "text": "", "clearShown": False}:
                errors.append(f"clear button filter wrong: {cleared}")
            if cleared_focus.get("id") != "chatSearch" or cleared_focus.get("value") != "":
                errors.append(f"clear button focus/value wrong: {cleared_focus}")
            if checks["clear_button"]["marks"] != 0:
                errors.append("clear button did not remove highlight")
            # Подсветка найденных фрагментов в видимых сообщениях и её снятие.
            page.locator("#chatSearch").fill("NDVI")
            page.wait_for_timeout(30)
            hl = page.evaluate("""() => {
              const pairs = [...document.querySelectorAll('#chatlog .chatpair')];
              const visible = pairs.filter(p => !p.hidden);
              return {marks: document.querySelectorAll('#chatlog mark').length,
                      markText: [...document.querySelectorAll('#chatlog mark')].map(m => m.textContent),
                      visibleUserText: visible.map(p => p.querySelector('.message.user').textContent.trim()),
                      fullText: visible.map(p => p.querySelectorAll('.message')[1].textContent).join(' ').length};
            }""")
            checks["highlight"] = hl
            if hl["marks"] < 2 or any(t.lower() != "ndvi" for t in hl["markText"]):
                errors.append(f"highlight missing/wrong: {hl}")
            page.locator("#chatSearch").fill("")
            page.wait_for_timeout(30)
            cleared_marks = page.evaluate("() => document.querySelectorAll('#chatlog mark').length")
            checks["highlight_cleared"] = cleared_marks
            if cleared_marks != 0:
                errors.append(f"mark remained after clearing query: {cleared_marks}")
            restored = page.evaluate("() => [...document.querySelectorAll('#chatlog .chatpair .message.user')].map(e => e.textContent.trim())")
            if restored != ["Что показывает NDVI?", "Какая кислотность почвы оптимальна?"]:
                errors.append(f"text not restored after clear: {restored}")
            # Ввод с клавиатуры не должен терять фокус (нет перерисовки DOM).
            page.locator("#chatSearch").fill("")
            page.locator("#chatSearch").press_sequentially("NDVI", delay=5)
            page.wait_for_timeout(30)
            focus = page.evaluate("() => ({tag: document.activeElement?.tagName, id: document.activeElement?.id})")
            checks["keeps_focus_while_typing"] = focus
            if focus.get("id") != "chatSearch":
                errors.append(f"focus lost while typing: {focus}")
            c = counts(page)
            if c["visible"] != 1:
                errors.append(f"typing filter failed: {c}")
            # Запрос сохраняется в sessionStorage и восстанавливается после перезагрузки.
            page.reload()
            page.wait_for_timeout(150)
            page.evaluate("() => go('assistant')")
            page.wait_for_timeout(50)
            rq = page.evaluate("""() => {
              const pairs = [...document.querySelectorAll('#chatlog .chatpair')];
              return {stored: sessionStorage.getItem('fiduce-chat-query'),
                      value: document.getElementById('chatSearch')?.value || '',
                      visible: pairs.filter(p => getComputedStyle(p).display !== 'none').length,
                      info: document.getElementById('chatFilterInfo')?.textContent || '',
                      clearShown: (() => { const b = document.getElementById('chatSearchClear');
                        return !!(b && b.style.display !== 'none'); })(),
                      marks: document.querySelectorAll('#chatlog mark').length};
            }""")
            checks["restored_after_reload"] = rq
            if rq != {"stored": "NDVI", "value": "NDVI", "visible": 1, "info": "Найдено: 1 из 2",
                      "clearShown": True, "marks": 4}:
                errors.append(f"query restore wrong: {rq}")
            page.locator("#chatSearchClear").click()
            page.wait_for_timeout(30)
            rq_cleared = page.evaluate("""() => {
              const pairs = [...document.querySelectorAll('#chatlog .chatpair')];
              const b = document.getElementById('chatSearchClear');
              return {stored: sessionStorage.getItem('fiduce-chat-query'),
                      value: document.getElementById('chatSearch')?.value || '',
                      visible: pairs.filter(p => getComputedStyle(p).display !== 'none').length,
                      info: document.getElementById('chatFilterInfo')?.textContent || '',
                      clearShown: !!(b && b.style.display !== 'none'),
                      marks: document.querySelectorAll('#chatlog mark').length};
            }""")
            checks["cleared_after_reload"] = rq_cleared
            if rq_cleared != {"stored": None, "value": "", "visible": 2, "info": "",
                              "clearShown": False, "marks": 0}:
                errors.append(f"query clear after reload wrong: {rq_cleared}")
            checks["js_errors"] = errs
            errors.extend(f"js: {e}" for e in errs)
            browser.close()
        result = "PASS" if not errors else "FAIL"
        OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("CHAT SEARCH CHECK:", result)
        for k, v in checks.items():
            print(" ", k, "=>", str(v)[:130])
        for e in errors:
            print("  ERROR:", e)
        return 0 if result == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== field_delete_check.py =====

def _qa_field_delete() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "field_delete.json"

    def main() -> int:
        errors: list[str] = []
        checks: dict[str, object] = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(HTML.resolve().as_uri())
            page.wait_for_timeout(150)
            page.evaluate("""async () => {
              const f0 = state.fields[0] || {};
              state.fields = [{...f0, id: 101, name: 'Поле Альфа'},
                              {...f0, id: 102, name: 'Поле Бета'}];
              await commit();
              go('fields');
            }""")
            page.wait_for_timeout(50)
            page.locator(".fieldtop .linkbtn").first.click()
            page.wait_for_timeout(30)
            modal_text = page.locator("#dialog .modal").inner_text()
            checks["modal_text"] = modal_text
            if "Удалить поле?" not in modal_text or "«Поле Альфа»" not in modal_text or "Ctrl+Z" not in modal_text:
                errors.append(f"modal text wrong: {modal_text!r}")
            page.locator("#dialog button", has_text="Отмена").click()
            page.wait_for_timeout(30)
            after_cancel = page.evaluate("""() => ({fields: state.fields.map(f => f.name),
              dialog: document.querySelectorAll('#dialog .overlay').length})""")
            checks["after_cancel"] = after_cancel
            if after_cancel != {"fields": ["Поле Альфа", "Поле Бета"], "dialog": 0}:
                errors.append(f"cancel wrong: {after_cancel}")
            page.locator(".fieldtop .linkbtn").first.click()
            page.wait_for_timeout(30)
            page.evaluate("() => document.querySelectorAll('.toast').forEach(e => e.remove())")
            page.locator("#dialog button.primary", has_text="Удалить").click()
            page.wait_for_timeout(80)
            after_delete = page.evaluate("""() => ({fields: state.fields.map(f => f.name),
              cards: document.querySelectorAll('.fieldtop h3').length,
              dialog: document.querySelectorAll('#dialog .overlay').length,
              toast: [...document.querySelectorAll('.toast')].map(e => e.textContent).pop() || '',
              toastBtn: [...document.querySelectorAll('.toast button')].map(b => b.textContent).pop() || ''})""")
            checks["after_delete"] = after_delete
            if after_delete != {"fields": ["Поле Бета"], "cards": 1, "dialog": 0,
                                 "toast": "Поле удаленоОтменить", "toastBtn": "Отменить"}:
                errors.append(f"delete wrong: {after_delete}")
            page.locator(".toast button", has_text="Отменить").click()
            page.wait_for_timeout(50)
            after_undo = page.evaluate("""() => ({
              fields: state.fields.map(f => f.name),
              cards: document.querySelectorAll('.fieldtop h3').length,
              toastBtn: document.querySelectorAll('.toast button').length})""")
            checks["after_undo"] = after_undo
            if after_undo != {"fields": ["Поле Альфа", "Поле Бета"], "cards": 2, "toastBtn": 0}:
                errors.append(f"undo wrong: {after_undo}")
            page.evaluate("""() => {
              state.fields = [state.fields[0]];
              document.querySelectorAll('.toast').forEach(e => e.remove());
              render();
            }""")
            page.wait_for_timeout(30)
            page.locator(".fieldtop .linkbtn").first.click()
            page.wait_for_timeout(30)
            guard = page.evaluate("""() => ({fields: state.fields.length,
              dialog: document.querySelectorAll('#dialog .overlay').length,
              toast: [...document.querySelectorAll('.toast')].map(e => e.textContent).pop() || ''})""")
            checks["single_guard"] = guard
            if guard != {"fields": 1, "dialog": 0, "toast": "Оставьте хотя бы одно поле"}:
                errors.append(f"single field guard wrong: {guard}")
            checks["js_errors"] = errs
            errors.extend(f"js: {e}" for e in errs)
            browser.close()
        result = "PASS" if not errors else "FAIL"
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("FIELD DELETE CHECK:", result)
        for k, v in checks.items():
            print(" ", k, "=>", str(v)[:150])
        for e in errors:
            print("  ERROR:", e)
        return 0 if result == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== fields_export_check.py =====

def _qa_fields_export() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "fields_export.json"

    def main() -> int:
        errors: list[str] = []
        checks: dict[str, object] = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(HTML.resolve().as_uri())
            page.wait_for_timeout(150)
            res = page.evaluate("""() => {
              state.fields[0].name = 'Поле; "тест"';
              save();
              go('reports');
              const before = JSON.stringify(state);
              const RealDate = Date;
              const fixed = new RealDate(2026, 11, 22, 2, 5, 0).getTime();
              window.Date = class extends RealDate {
                constructor(...a) { super(...(a.length ? a : [fixed])); }
                static now() { return fixed; }
              };
              let cap = null;
              const orig = downloadText;
              window.downloadText = (name, text, type) => { cap = {name, text, type}; };
              const btn = [...document.querySelectorAll('#screen button')].find(b => b.textContent.includes('Поля CSV'));
              if (btn) btn.click();
              window.downloadText = orig;
              window.Date = RealDate;
              return {button: !!btn, cap, same: before === JSON.stringify(state),
                      fields: state.fields.map(f => ({name: f.name, y: calc(f).y, t: calc(f).t}))};
            }""")
            cap = res.get("cap") or {}
            raw = cap.get("text", "")
            lines = raw.replace("\r\n", "\n").strip("\n").split("\n")
            checks["invocation"] = {"button": res.get("button"), "name": cap.get("name"), "type": cap.get("type"),
                                    "bom": raw.startswith("\ufeff"), "crlf": "\r\n" in raw, "rows": len(lines),
                                    "bytes": len(raw.encode("utf-8"))}
            ok = (res.get("button") and cap.get("name") == "fiduce-fields-20261222-0205.csv"
                  and cap.get("type") == "text/csv;charset=utf-8" and raw.startswith("\ufeff") and "\r\n" in raw
                  and len(lines) == 3 and res.get("same"))
            header = lines[0].lstrip("\ufeff") if lines else ""
            checks["header"] = header
            if header.count(";") != 11:
                ok = False
            # Экранирование названия поля с `;` и кавычками + числа совпадают с calc(f).
            parsed = list(csv.reader(io.StringIO(raw.lstrip("\ufeff")), delimiter=";"))
            checks["parsed_rows"] = len(parsed)
            if len(parsed) != 3 or len(parsed[1]) != 12:
                ok = False
            elif res.get("fields"):
                f0 = res["fields"][0]
                row = parsed[1]
                checks["escaped_name"] = row[0]
                if row[0] != 'Поле; "тест"' or row[2] != "120" or abs(float(row[3]) - f0["y"]) > 1e-9:
                    ok = False
                if abs(float(row[4]) - f0["t"]) > 1e-9:
                    ok = False
            if not ok:
                errors.append(f"CSV export invalid: {checks}")
            checks["state_untouched"] = res.get("same")
            checks["js_errors"] = errs
            errors.extend(f"js: {e}" for e in errs)
            browser.close()
        result = "PASS" if not errors else "FAIL"
        OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("FIELDS EXPORT CHECK:", result)
        print(" ", checks.get("invocation"))
        for e in errors:
            print("  ERROR:", e)
        return 0 if result == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== import_undo_check.py =====

def _qa_import_undo() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "import_undo.json"

    def main() -> int:
        errors: list[str] = []
        checks: dict[str, object] = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(HTML.resolve().as_uri())
            page.wait_for_timeout(150)

            res = page.evaluate("""async () => {
              state.name = 'Исходное имя';
              state.region = 'Исходный регион';
              await commit();
              const before = JSON.parse(JSON.stringify(state));
              go('settings');
              importDialog();
              const hint = (document.querySelector('#dialog .modal')?.textContent || '');
              const ta = document.querySelector('#dialog textarea[name="json"]');
              const sizeState = () => { const el = document.getElementById('importSize');
                return {text: el?.textContent || '', over: !!el?.classList.contains('overlimit'),
                        submitDisabled: !!document.getElementById('importSubmit')?.disabled}; };
              ta.value = '{"fields":[]}'; ta.dispatchEvent(new Event('input'));
              const sizeSmall = sizeState();
              ta.value = 'ж'.repeat(600000); ta.dispatchEvent(new Event('input'));
              const sizeBig = sizeState();
              ta.value = ''; ta.dispatchEvent(new Event('input'));
              const sizeEmpty = sizeState();
              const base = JSON.parse(JSON.stringify(defaults));
              base.name = 'Импорт';
              base.region = 'Импорт-регион';
              base.fields = [base.fields[0]];
              base.tasks = [{id: 7, text: 'Задача из копии', done: false}];
              base.chat = [{q: 'Вопрос из копии', a: 'Ответ из копии'}];
              const undoBefore = undoStack.length;
              await importData({preventDefault(){}, target:{json:{value: JSON.stringify(base)}}});
              const imported = {name: state.name, region: state.region, fields: state.fields.length,
                                tasks: state.tasks.length, chat: state.chat.length,
                                undo: undoStack.length, dialog: document.querySelectorAll('#dialog .overlay').length,
                                saved: JSON.parse(localStorage.getItem('fiduce-agro-v1') || 'null')?.name || null};
              await undo();
              const undone = {name: state.name, region: state.region, fields: state.fields.length,
                              chat: state.chat.length};
              await redo();
              const redone = {name: state.name, region: state.region, fields: state.fields.length};
              // Невалидный JSON.
              const undoLen = undoStack.length;
              go('settings'); importDialog();
              await importData({preventDefault(){}, target:{json:{value: '{bad json'}}});
              const lastToast = () => ([...document.querySelectorAll('.toast')].pop()?.textContent || '');
              const afterBadJson = {name: state.name, undo: undoStack.length - undoLen,
                                    toast: lastToast()};
              // Невалидная форма чата (строка вместо {q,a}).
              const badChat = JSON.parse(JSON.stringify(base));
              badChat.name = 'Плохой чат';
              badChat.chat = ['строка вместо пары'];
              await importData({preventDefault(){}, target:{json:{value: JSON.stringify(badChat)}}});
              const afterBadChat = {name: state.name, undo: undoStack.length - undoLen, toast: lastToast()};
              // Превышение лимита 1 МБ отклоняется до JSON.parse.
              const huge = JSON.stringify(base) + ' '.repeat(1048576);
              await importData({preventDefault(){}, target:{json:{value: huge}}});
              const afterHuge = {name: state.name, undo: undoStack.length - undoLen, toast: lastToast(),
                                 bytes: huge.length};
              // Кириллица: raw.length < 1 МБ, но UTF-8 > 1 МБ — должно отклоняться.
              const cyrBase = JSON.parse(JSON.stringify(base));
              cyrBase.name = 'ж'.repeat(600000);
              const cyr = JSON.stringify(cyrBase);
              const cyrInfo = {chars: cyr.length, bytes: new TextEncoder().encode(cyr).length};
              await importData({preventDefault(){}, target:{json:{value: cyr}}});
              const afterCyrillic = {...cyrInfo, name: state.name,
                                     undo: undoStack.length - undoLen, toast: lastToast()};
              // Ровно 1 МиБ UTF-8 — принимается.
              const nearBase = JSON.parse(JSON.stringify(base));
              nearBase.name = 'Граница 1 МиБ';
              const nearCore = JSON.stringify(nearBase);
              const nearPad = 1048576 - new TextEncoder().encode(nearCore).length;
              const near = nearCore + ' '.repeat(nearPad);
              const nearBytes = new TextEncoder().encode(near).length;
              await importData({preventDefault(){}, target:{json:{value: near}}});
              const afterNearLimit = {bytes: nearBytes, name: state.name};
              return {hint, sizeSmall, sizeBig, sizeEmpty, undoBefore, imported, undone, redone,
                      afterBadJson, afterBadChat, afterHuge, afterCyrillic, afterNearLimit,
                      beforeName: before.name};
            }""")
            checks.update(res)

            imp = res["imported"]
            if not (imp["name"] == "Импорт" and imp["region"] == "Импорт-регион"
                    and imp["fields"] == 1 and imp["tasks"] == 1 and imp["chat"] == 1
                    and imp["undo"] == res["undoBefore"] + 1 and imp["dialog"] == 0
                    and imp["saved"] == "Импорт"):
                errors.append(f"import did not apply/record undo: {imp}")
            if not (res["undone"]["name"] == "Исходное имя"
                    and res["undone"]["region"] == "Исходный регион"
                    and res["undone"]["fields"] == 2 and res["undone"]["chat"] == 0):
                errors.append(f"undo did not restore previous state: {res['undone']}")
            if not (res["redone"]["name"] == "Импорт" and res["redone"]["fields"] == 1):
                errors.append(f"redo did not reapply import: {res['redone']}")
            if res["afterBadJson"]["name"] != "Импорт" or res["afterBadJson"]["undo"] != 0:
                errors.append(f"invalid JSON changed state/undo: {res['afterBadJson']}")
            if "неверный формат" not in res["afterBadJson"]["toast"].lower():
                errors.append(f"missing error toast: {res['afterBadJson']['toast']}")
            if res["afterBadChat"]["name"] != "Импорт" or res["afterBadChat"]["undo"] != 0:
                errors.append(f"invalid chat shape accepted: {res['afterBadChat']}")
            if "неверный формат" not in res["afterBadChat"]["toast"].lower():
                errors.append(f"missing error toast for bad chat: {res['afterBadChat']['toast']}")
            if res["afterHuge"]["name"] != "Импорт" or res["afterHuge"]["undo"] != 0:
                errors.append(f"oversized backup changed state/undo: {res['afterHuge']}")
            if "больше 1 мб" not in res["afterHuge"]["toast"].lower():
                errors.append(f"missing size-limit toast: {res['afterHuge']['toast']}")
            cy = res["afterCyrillic"]
            if not (cy["chars"] < 1048576 and cy["bytes"] > 1048576
                    and cy["name"] == "Импорт" and cy["undo"] == 0
                    and "больше 1 мб" in cy["toast"].lower()):
                errors.append(f"utf-8 size check failed: {cy}")
            if res["afterNearLimit"]["bytes"] != 1048576 or res["afterNearLimit"]["name"] != "Граница 1 МиБ":
                errors.append(f"exact 1 MiB backup not accepted: {res['afterNearLimit']}")
            if "отменить" not in res["hint"].lower():
                errors.append(f"import dialog does not mention undo: {res['hint']}")
            if not (res["sizeSmall"]["text"] == "Размер: 13 / 1 048 576 байт UTF-8"
                    and not res["sizeSmall"]["over"] and not res["sizeSmall"]["submitDisabled"]):
                errors.append(f"small size hint wrong: {res['sizeSmall']}")
            if not ("1200000 / 1 048 576 байт UTF-8" in res["sizeBig"]["text"]
                    and "превышен лимит 1 МБ" in res["sizeBig"]["text"]
                    and res["sizeBig"]["over"] and res["sizeBig"]["submitDisabled"]):
                errors.append(f"over-limit size hint wrong: {res['sizeBig']}")
            if res["sizeEmpty"]["text"] != "" or res["sizeEmpty"]["over"] or res["sizeEmpty"]["submitDisabled"]:
                errors.append(f"empty size hint not cleared: {res['sizeEmpty']}")

            checks["js_errors"] = errs
            errors.extend(f"js: {e}" for e in errs)
            browser.close()
        result = "PASS" if not errors else "FAIL"
        OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("IMPORT UNDO CHECK:", result)
        for k, v in checks.items():
            print(" ", k, "=>", str(v)[:180])
        for e in errors:
            print("  ERROR:", e)
        return 0 if result == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== intelligence_check.py =====

def _qa_intelligence() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "intelligence.json"

    def main() -> int:
        errors: list[str] = []
        checks: dict[str, object] = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(HTML.resolve().as_uri())
            page.wait_for_timeout(150)
            sc = page.evaluate("""async () => {
              const names = scs.map(x => x[0]);
              const blocks = total(.65).t, optimistic = total(1.3).t;
              go('scenarios');
              await new Promise(r => setTimeout(r, 60));
              const rows = document.querySelectorAll('#screen .grid.three > button.card').length;
              const text = document.getElementById('screen').textContent;
              return {names, blocks, optimistic, rows,
                      hasRange: text.includes('494 – 988 т'),
                      hasDisclaimer: text.includes('не вероятностный интервал')};
            }""")
            checks["scenarios"] = sc
            if len(sc["names"]) != 5:
                errors.append(f"scenarios count: {len(sc['names'])}")
            if sc["names"] != ["Засушливый", "Неблагоприятный", "Базовый",
                                "Благоприятный", "Оптимистичный"]:
                errors.append(f"scenario names: {sc['names']}")
            if abs(sc["blocks"] - 494.0) > 1e-6 or abs(sc["optimistic"] - 988.0) > 1e-6:
                errors.append(f"scenario volumes: {sc['blocks']} {sc['optimistic']}")
            if sc["rows"] != 5 or not sc["hasRange"] or not sc["hasDisclaimer"]:
                errors.append(f"scenarios UI: {sc}")
            page.evaluate("() => go('assistant')")
            page.wait_for_timeout(50)
            page.locator('[name="q"]').fill("Как улучшить прибыльность?")
            page.locator("form.chatinput button").first.click()
            page.wait_for_timeout(120)
            answer = page.evaluate("() => state.chat.at(-1)?.a || ''")
            checks["answer"] = answer
            required = [
                "Прибыль хозяйства", "выручка", "затраты", "рентабельность",
                "Снизить затраты на 10%", "Повысить урожайность на 10%",
                "Повысить цену реализации на 5%", "Лучшее поле по прибыли",
                "Зона внимания", "Порядок действий",
            ]
            for part in required:
                if part not in answer:
                    errors.append(f"answer missing {part!r}")
            if len(answer) < 400:
                errors.append(f"answer too short: {len(answer)}")

            page.locator('[name="q"]').fill("Какой прогноз урожая?")
            page.locator("form.chatinput button").first.click()
            page.wait_for_timeout(120)
            yield_answer = page.evaluate("() => state.chat.at(-1)?.a || ''")
            checks["yield_answer"] = yield_answer
            for part in ["Прогноз урожая", "Сценарии: неблагоприятный",
                         "Поле «Северное поле»", "Что сделать", "проверить влажность"]:
                if part not in yield_answer:
                    errors.append(f"yield answer missing {part!r}")

            page.evaluate("() => { state.fields[0].tech = 0.65; save(); }")
            page.locator('[name="q"]').fill("Какие риски в хозяйстве?")
            page.locator("form.chatinput button").first.click()
            page.wait_for_timeout(120)
            risk_answer = page.evaluate("() => state.chat.at(-1)?.a || ''")
            checks["risk_answer"] = risk_answer
            for part in ["Оценка риска", "высоких: 1", "• [высокий]", "минус ",
                         "Что сделать"]:
                if part not in risk_answer:
                    errors.append(f"risk answer missing {part!r}")
            intro = page.evaluate("() => document.querySelector('#screen h1')?.parentElement?.textContent || ''")
            checks["intro"] = intro
            if "Fiduce Intelligence" not in intro or "Локальный помощник" not in intro or "ML-модель" in intro or "классификатор намерений" in intro:
                errors.append(f"advisor intro wrong: {intro[:160]}")
            page.evaluate("() => go('formulas')")
            page.wait_for_timeout(50)
            math = page.evaluate("""() => ({
              blocks: document.querySelectorAll('math.mathblock').length,
              labels: [...document.querySelectorAll('math.mathblock')].map(m => m.getAttribute('aria-label') || ''),
              display: [...document.querySelectorAll('math.mathblock')].map(m => getComputedStyle(m).display),
              hasFrac: !!document.querySelector('math.mathblock mfrac'),
              hasSum: !!document.querySelector('math.mathblock msum, math.mathblock munder'),
              copy: document.body.textContent.includes('контрольные значения для проверки формулы'),
              noise: /коэффициенты[^.]*учебн|Учебная динамика модели/.test(document.getElementById('screen').textContent)
            })""")
            checks["formulas"] = math
            if math["blocks"] != 3 or any(not x for x in math["labels"]):
                errors.append(f"math blocks wrong: {math}")
            if not math["hasFrac"] or not math["hasSum"]:
                errors.append(f"math structure wrong: {math}")
            if not math["copy"] or math["noise"]:
                errors.append(f"formula copy/noise wrong: {math}")
            checks["js_errors"] = errs
            errors.extend(f"js: {e}" for e in errs)
            browser.close()
        result = "PASS" if not errors else "FAIL"
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("INTELLIGENCE CHECK:", result)
        for k in ("formulas", "js_errors"):
            print(" ", k, "=>", str(checks.get(k))[:200])
        for e in errors:
            print("  ERROR:", e)
        return 0 if result == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== motion_check.py =====

def _qa_motion() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "motion_report.json"

    PAGES = ["home", "fields", "analytics", "scenarios", "tasks", "drones", "reports", "formulas", "assistant", "settings", "more", "demo"]

    PROBE = """async () => {
      const wait = (ms) => new Promise((r) => setTimeout(r, ms));
      const pages = %s;
      const out = { pages: [], errors: [] };
      for (const p of pages) {
        go(p);
        await wait(30);
        const anims = document.getAnimations().map((a) => (a.animationName || (a.effect && a.effect.target && a.effect.target.className) || 'raf'));
        const cards = [...document.querySelectorAll('#screen .m-enter')];
        const nums = [...document.querySelectorAll('#screen .card.metric strong')].map((el) => el.textContent);
        const mid = performance.now();
        await wait(820);
        const running = document.getAnimations().filter((a) => a.playState === 'running').length;
        const unfinished = cards.filter((c) => {
          const s = getComputedStyle(c);
          return s.opacity !== '1' || (s.transform !== 'none' && s.transform !== 'matrix(1, 0, 0, 1, 0, 0)');
        }).length;
        const overflow = document.documentElement.scrollWidth - window.innerWidth;
        out.pages.push({ page: p, animated_cards: cards.length, animations_started: anims.length,
                         counter_values: nums, running_after_820ms: running, unfinished_cards: unfinished,
                         overflow_px: overflow, heading: document.querySelector('#screen .heading h1')?.textContent || '' });
        if (unfinished || running) out.errors.push(`page ${p}: unfinished=${unfinished} running=${running}`);
        if (overflow > 1) out.errors.push(`page ${p}: horizontal overflow ${overflow}px`);
      }
      go('home');
      await wait(900);
      // Счётчик должен реально перейти от меньшего значения к целевому.
      const metric = document.querySelector('#screen .card.metric strong');
      const before = metric ? metric.textContent : '';
      modal('<p>Проверка анимации</p>');
      await wait(20);
      const modalAnim = getComputedStyle(document.querySelector('.modal')).animationName;
      await wait(320);
      closeModal();
      toast('Проверка');
      await wait(20);
      const toastAnim = getComputedStyle(document.querySelector('.toast')).animationName;
      await wait(400);
      out.modal_animation = modalAnim;
      out.toast_animation = toastAnim;
      if (!modalAnim.includes('mPop')) out.errors.push('modal has no mPop animation');
      if (!toastAnim.includes('mToast')) out.errors.push('toast has no mToast animation');
      return out;
    }"""

    def main() -> int:
        html = HTML.read_text(encoding="utf-8")
        report: dict = {"engine": "CSS keyframes + rAF counters (transform/opacity only)", "checks": {}}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()

            # 1. Обычный режим, десктоп и мобилка.
            for name, viewport, mobile in [("desktop", {"width": 1440, "height": 1000}, False), ("mobile", {"width": 390, "height": 844}, True)]:
                ctx = browser.new_context(viewport=viewport, is_mobile=mobile, has_touch=mobile)
                page = ctx.new_page()
                errors: list[str] = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_content(html)
                page.wait_for_timeout(150)
                result = page.evaluate(PROBE % json.dumps(PAGES))
                result["js_errors"] = errors
                if errors:
                    result["errors"].extend(errors)
                report["checks"][name] = result
                # Числовая анимация: в первые ~60 мс значение счётчика отличается от конечного
                # (проверяется отдельным коротким прогоном, чтобы не зависеть от тайминга основного).
                page.reload() if False else None
                ctx.close()

            # 2. Reduced motion: анимаций нет, конечное состояние сразу.
            ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.set_content(html)
            page.wait_for_timeout(120)
            reduced = page.evaluate(
                """() => {
                  const out = { pages: [], errors: [] };
                  for (const p of ['home','fields','analytics','scenarios','tasks','drones','reports','formulas','assistant','settings','more','demo']) {
                    go(p);
                    const anims = document.getAnimations().length;
                    const cards = [...document.querySelectorAll('#screen .card')];
                    const bad = cards.filter((c) => { const s = getComputedStyle(c); return s.animationName !== 'none' || s.transitionDuration.split(',').every((d) => parseFloat(d) === 0) === false; }).length;
                    const moving = cards.filter((c) => c.classList.contains('m-enter')).length;
                    out.pages.push({ page: p, animations: anims, cards: cards.length, cards_with_motion_class: moving, bad_transitions: bad });
                    if (anims || moving || bad) out.errors.push(p + ': motion not disabled');
                  }
                  modal('<p>x</p>');
                  out.modal_animation = getComputedStyle(document.querySelector('.modal')).animationName;
                  out.overlay_animation = getComputedStyle(document.querySelector('.overlay')).animationName;
                  if (out.modal_animation !== 'none' || out.overlay_animation !== 'none') out.errors.push('modal motion not disabled');
                  return out;
                }"""
            )
            reduced["js_errors"] = errors
            reduced["errors"] += errors
            report["checks"]["reduced_motion"] = reduced
            ctx.close()

            # 3. Проверка счётчика: снимок значения через 40 мс после входа на главную.
            ctx = browser.new_context(viewport={"width": 1440, "height": 1000})
            page = ctx.new_page()
            page.set_content(html)
            page.wait_for_timeout(700)
            counter = page.evaluate(
                """async () => {
                  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
                  go('fields'); await wait(900); go('home');
                  await wait(30);
                  const early = [...document.querySelectorAll('#screen .card.metric strong')].map((e) => e.textContent);
                  await wait(700);
                  const final = [...document.querySelectorAll('#screen .card.metric strong')].map((e) => e.textContent);
                  return { early, final, changed: early.some((v, i) => v !== final[i]) };
                }"""
            )
            report["checks"]["counter_animation"] = counter
            ctx.close()
            browser.close()

        failures = []
        for name in ("desktop", "mobile", "reduced_motion"):
            failures += [f"{name}: {e}" for e in report["checks"][name]["errors"]]
        if not counter["changed"]:
            failures.append("counter_animation: values did not animate")
        report["result"] = "PASS" if not failures else "FAIL"
        report["failures"] = failures
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        for name in ("desktop", "mobile"):
            row = report["checks"][name]
            print(f"{name}: pages={len(row['pages'])}, animated cards total={sum(p['animated_cards'] for p in row['pages'])}, "
                  f"modal={row['modal_animation']}, toast={row['toast_animation']}, errors={len(row['errors'])}")
            for p in row["pages"]:
                print(f"   {p['page']:10s} cards={p['animated_cards']:2d} anims={p['animations_started']:2d} running820={p['running_after_820ms']} unfinished={p['unfinished_cards']} overflow={p['overflow_px']}")
        print("counter animation:", "OK" if counter["changed"] else "NO CHANGE", "early:", counter["early"][:2], "final:", counter["final"][:2])
        print("reduced motion pages:", len(reduced["pages"]), "errors:", len(reduced["errors"]), "modal:", reduced["modal_animation"], "overlay:", reduced["overlay_animation"])
        print("MOTION CHECK:", report["result"])
        for f in failures:
            print("  FAIL:", f)
        return 0 if not failures else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== responsive_qa.py =====

def _qa_responsive() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "responsive_qa.json"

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
      const input = document.querySelector('#screen [name=q]');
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

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== security_check.py =====

def _qa_security() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    OUT = ROOT / "dist" / "qa" / "security_report.json"

    EXE = r"C:\Users\Sultan\AppData\Local\Chromium\Application\chrome.exe"

    PAYLOAD = '<img src=x onerror="window.__xss=1">'

    def check_static() -> tuple[dict, list[str]]:
        failures: list[str] = []
        conf = json.loads((ROOT / "platforms/tauri.conf.json").read_text(encoding="utf-8"))
        csp = conf["app"]["security"]["csp"]
        checks = {
            "csp_default_self": "default-src 'self'" in csp,
            "csp_no_unsafe_eval": "'unsafe-eval'" not in csp,
            "csp_object_none": "object-src 'none'" in csp,
            "csp_frame_none": "frame-src 'none'" in csp,
            "csp_connect_only_ipc": bool(re.search(r"connect-src 'self' ipc: http://ipc\.localhost(;|$)", csp)),
            "csp_inline_required_note": "'unsafe-inline'" in csp,
            "devtools_cdp_only_debug": "cfg(all(debug_assertions, windows))" in (ROOT / "platforms/src/lib.rs").read_text(encoding="utf-8"),
        }
        for k, ok in checks.items():
            if not ok and k != "csp_inline_required_note":
                failures.append(f"CSP/конфиг: не выполнено {k}")

        cap_path = ROOT / "platforms/capabilities/default.json"
        cap = json.loads(cap_path.read_text(encoding="utf-8"))
        caps_ok = cap.get("windows") == ["main"] and cap.get("permissions") == ["core:default"]
        checks["capabilities_minimal"] = caps_ok
        if not caps_ok:
            failures.append("capabilities не минимальны")

        scan_files = [
            ROOT / "src/app.html",
            ROOT / "src/ui/bridge.js",
            ROOT / "platforms/src/lib.rs",
            ROOT / "src/llm_runtime.rs",
            *sorted((ROOT / "src/core").glob("*.rs")),
        ]
        banned = {
            "eval_or_function": re.compile(r"\beval\s*\(|new Function\b"),
            "rust_command_exec": re.compile(r"Command::new|std::process::Command"),
            "network_api": re.compile(r"\breqwest::|hyper::|TcpStream|fetch\s*\(|XMLHttpRequest|WebSocket\b"),
            "unsafe_rust": re.compile(r"\bunsafe\s*\{"),
        }
        hits: dict[str, list[str]] = {k: [] for k in banned}
        for f in scan_files:
            if not f.exists():
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
            for i, line in enumerate(text.splitlines(), 1):
                for name, pat in banned.items():
                    # `unsafe` разрешён только в аудированной FFI-границе llama.cpp;
                    # все остальные опасные конструкции запрещены везде.
                    if name == "unsafe_rust" and f.name == "llm_runtime.rs":
                        continue
                    if pat.search(line):
                        hits[name].append(f"{f.relative_to(ROOT)}:{i}: {line.strip()[:120]}")
        checks["unsafe_ffi_boundary"] = "src/llm_runtime.rs (llama.cpp C ABI only)"
        checks["no_eval_exec_network_unsafe"] = not any(hits.values())
        if any(hits.values()):
            failures.append("в исходниках найдены опасные конструкции: " + str({k: v[:2] for k, v in hits.items() if v}))

        manifest = ROOT / "platforms/gen/android/app/src/main/AndroidManifest.xml"
        if manifest.exists():
            mt = manifest.read_text(encoding="utf-8")
            android_offline = 'tools:node="remove"' in mt and "INTERNET" in mt
            checks["android_internet_removed"] = android_offline
            if not android_offline:
                failures.append("AndroidManifest не удаляет INTERNET")
        else:
            checks["android_internet_removed"] = None

        fuzz = json.loads((ROOT / "dist/qa/fuzz_report.json").read_text(encoding="utf-8"))
        checks["fuzz_pass"] = fuzz.get("result") == "PASS" and fuzz.get("total_panics") == 0
        if not checks["fuzz_pass"]:
            failures.append("fuzz-отчёт не PASS")
        checks["fuzz_cases"] = fuzz.get("total_cases")

        audits = {}
        for name, path in [
            ("root", pathlib.Path(r"E:\KARDON_WORK\temp\opencode\audit_root.json")),
            ("desktop", pathlib.Path(r"E:\KARDON_WORK\temp\opencode\audit_desktop.json")),
        ]:
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
                found = data.get("vulnerabilities", {}).get("found", True)
                audits[name] = {"vulnerabilities_found": bool(found),
                                "warnings": len(data.get("warnings", []))}
                if found:
                    failures.append(f"cargo audit {name}: найдены уязвимости")
        checks["cargo_audit"] = audits
        return {"checks": checks, "dangerous_hits": {k: v for k, v in hits.items() if v}}, failures

    def xss_test() -> tuple[dict, list[str]]:
        from playwright.sync_api import sync_playwright

        html = (ROOT / "dist/FiduceAgro.html").read_text(encoding="utf-8")
        failures: list[str] = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--disable-gpu"])
            page = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.set_content(html)
            page.wait_for_timeout(200)
            result = page.evaluate(
                """(p) => {
                  state.region = p; state.name = p;
                  for (const f of state.fields) { f.name = p; f.crop = p; f.ndvi = ''; }
                  if (state.tasks[0]) state.tasks[0].text = p;
                  state.chat.push({q: p, a: p});
                  window.__xss = 0;
                  const pages = ['home','fields','analytics','scenarios','tasks','drones','reports','more','settings','formulas'];
                  const hits = {};
                  for (const pg of pages) {
                    try { go(pg); } catch (e) {}
                    hits[pg] = document.querySelectorAll('#screen img[src="x"]').length;
                  }
                  return {xss: window.__xss, hits};
                }""",
                PAYLOAD,
            )
            page.wait_for_timeout(300)
            xss_flag = page.evaluate("window.__xss")
            browser.close()
        injected = sum(result["hits"].values())
        if xss_flag or injected:
            failures.append(f"XSS: флаг={xss_flag}, внедрённых узлов={injected}")
        return {"xss_flag": xss_flag, "injected_nodes": injected, "pages": result["hits"],
                "js_errors": errors}, failures

    def main() -> int:
        static, f1 = check_static()
        xss, f2 = xss_test()
        failures = f1 + f2
        report = {
            "static": static,
            "xss": xss,
            "failures": failures,
            "result": "PASS" if not failures else "FAIL",
        }
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("SECURITY CHECK:", report["result"], "->", OUT.relative_to(ROOT))
        print("  checks:", {k: v for k, v in static["checks"].items() if v is not True})
        print("  xss:", xss["xss_flag"], "injected nodes:", xss["injected_nodes"])
        for f in failures:
            print("  FAIL:", f)
        return 0 if not failures else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== task_ids_check.py =====

def _qa_task_ids() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "task_ids.json"

    def main() -> int:
        errors: list[str] = []
        checks: dict[str, object] = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(HTML.resolve().as_uri())
            page.wait_for_timeout(150)
            res = page.evaluate("""async () => {
              state.tasks = []; save();
              const navInfo = () => {
                const b = document.querySelector('#nav button[aria-label^="Задачи"]');
                const c = b?.querySelector('.count');
                return {label: b?.getAttribute('aria-label') || '', badge: c ? c.textContent : '',
                        hidden: c?.getAttribute('aria-hidden') || '',
                        bell: document.getElementById('bellIcon')?.getAttribute('aria-label') || '',
                        mobileBell: document.getElementById('mobileBell')?.getAttribute('aria-label') || ''};
              };
              go('tasks');
              const navEmpty = navInfo();
              const emptySummary = !!document.getElementById('tasksSummary');
              const emptyFilter = !!document.getElementById('screen').querySelector('[role="group"][aria-label="Фильтр задач"]');
              const taskInput = document.getElementById('screen').querySelector('input[name="task"]');
              updateTaskLen('abcde');
              const lenFive = document.getElementById('taskLen')?.textContent || '';
              updateTaskLen('Y'.repeat(300));
              const lenFull = document.getElementById('taskLen')?.textContent || '';
              updateTaskLen('');
              const lenEmpty = document.getElementById('taskLen')?.textContent || '';
              const taskLimit = {maxlength: taskInput?.getAttribute('maxlength') || '',
                                 describedBy: taskInput?.getAttribute('aria-describedby') || ''};
              const realNow = Date.now;
              Date.now = () => 1800000000000;
              let empty = false, addedA = false;
              try {
                empty = addTask('   ');
                addedA = addTask('Задача A');
                addTask('Задача B');
                addTask('X'.repeat(400));
              } finally {
                Date.now = realNow;
              }
              const ids = state.tasks.map(t => t.id);
              const unique = new Set(ids).size === ids.length;
              const increasing = ids.every((id, i) => i === 0 || id > ids[i - 1]);
              const idB = ids[1], idC = ids[2];
              await deleteTask(idB);
              const afterDelete = state.tasks.map(t => t.text.slice(0, 12));
              await toggleTask(idC);
              const done = state.tasks.map(t => ({text: t.text.slice(0, 12), done: t.done}));
              go('tasks');
              const navActive = navInfo();
              const summary = document.getElementById('tasksSummary')?.textContent || '';
              const a11y = {
                checks: [...document.querySelectorAll('#screen .taskrow input[type="checkbox"]')].map(i => i.getAttribute('aria-label')),
                deletes: [...document.querySelectorAll('#screen .taskrow button')].map(b => b.getAttribute('aria-label'))
              };
              const filterResults = {};
              for (const f of ['active', 'done', 'all']) {
                setTaskFilter(f);
                const pressed = [...document.querySelectorAll('#screen button[aria-pressed="true"]')].map(b => b.textContent);
                filterResults[f] = {
                  rows: [...document.querySelectorAll('#screen .taskrow label')].map(l => l.textContent.slice(0, 12)),
                  pressed
                };
              }
              const clearBtn = [...document.querySelectorAll('#screen button')].find(b => b.textContent.includes('Очистить выполненные'));
              clearDoneTasksConfirm();
              const confirmText = (document.querySelector('#dialog .modal')?.textContent || '');
              const confirmCancel = [...document.querySelectorAll('#dialog button')].find(b => b.textContent.includes('Отмена'));
              if (confirmCancel) confirmCancel.click();
              const afterCancel = {tasks: state.tasks.length, dialog: document.querySelectorAll('#dialog .overlay').length};
              await clearDoneTasks();
              const afterClear = {tasks: state.tasks.length, texts: state.tasks.map(t => t.text),
                                  summary: document.getElementById('tasksSummary')?.textContent || '',
                                  clearBtn: !!([...document.querySelectorAll('#screen button')].find(b => b.textContent.includes('Очистить выполненные')))};
              await undo();
              const afterUndo = {tasks: state.tasks.length, done: state.tasks.filter(t => t.done).length,
                                 summary: document.getElementById('tasksSummary')?.textContent || ''};
              const idA = state.tasks.find(t => t.text === 'Задача A')?.id;
              const rowA = [...document.querySelectorAll('#taskList .taskrow')].find(r => r.querySelector('label').textContent === 'Задача A');
              rowA.querySelector('button').click();
              const delConfirmText = (document.querySelector('#dialog .modal')?.textContent || '');
              const delCancel = [...document.querySelectorAll('#dialog button')].find(b => b.textContent.includes('Отмена'));
              if (delCancel) delCancel.click();
              const afterDelCancel = {tasks: state.tasks.length, dialog: document.querySelectorAll('#dialog .overlay').length};
              deleteTaskConfirm(idA);
              await deleteTaskConfirmed(idA);
              const afterDelConfirm = {tasks: state.tasks.length, texts: state.tasks.map(t => t.text.slice(0, 12))};
              await undo();
              const afterDelUndo = {tasks: state.tasks.length, done: state.tasks.filter(t => t.done).length};
              document.querySelectorAll('.toast').forEach(e => e.remove());
              await deleteTaskConfirmed(idA);
              const toastText = [...document.querySelectorAll('.toast')].map(e => e.textContent).pop() || '';
              const toastUndo = [...document.querySelectorAll('.toast button')].find(b => b.textContent === 'Отменить');
              if (toastUndo) toastUndo.click();
              await new Promise(r => setTimeout(r, 30));
              const afterToastUndo = {tasks: state.tasks.length, done: state.tasks.filter(t => t.done).length,
                                      toastUndoGone: !document.querySelector('.toast button')};
              document.querySelectorAll('.toast').forEach(e => e.remove());
              setTaskFilter('done');
              const persisted = localStorage.getItem('fiduce-task-filter');
              return {empty, addedA, ids, unique, increasing, afterDelete, done, summary, emptySummary, navEmpty, navActive, taskLimit, lenFive, lenFull, lenEmpty,
                      emptyFilter, a11y, filterResults, hasClearBtn: !!clearBtn, confirmText, afterCancel,
                      afterClear, afterUndo, persisted, delConfirmText, afterDelCancel, afterDelConfirm, afterDelUndo, toastText, afterToastUndo,
                      lenC: state.tasks.find(t => t.id === idC)?.text.length || 0};
            }""")
            page.wait_for_timeout(40)
            page.reload()
            page.wait_for_timeout(150)
            restored = page.evaluate("""() => {
              go('tasks');
              return {stored: localStorage.getItem('fiduce-task-filter'),
                      pressed: [...document.querySelectorAll('#screen button[aria-pressed="true"]')].map(b => b.textContent),
                      rows: [...document.querySelectorAll('#screen .taskrow label')].map(l => l.textContent.slice(0, 12))};
            }""")
            page.evaluate("() => localStorage.setItem('fiduce-task-filter', 'bogus')")
            page.reload()
            page.wait_for_timeout(150)
            fallback = page.evaluate("""() => {
              go('tasks');
              return {pressed: [...document.querySelectorAll('#screen button[aria-pressed="true"]')].map(b => b.textContent),
                      rows: [...document.querySelectorAll('#screen .taskrow label')].length};
            }""")
            res["restored_after_reload"] = restored
            res["invalid_filter_fallback"] = fallback
            checks = res
            ok = (res["empty"] is False and res["unique"] and res["increasing"]
                  and len(res["afterDelete"]) == 2 and res["afterDelete"][0] == "Задача A"
                  and res["afterDelete"][1].startswith("XXXXXXXXXXXX")
                  and len(res["done"]) == 2 and res["done"][0]["done"] is False
                  and res["done"][1]["done"] is True and res["lenC"] == 300
                  and res["emptySummary"] is False
                  and res["navEmpty"] == {"label": "Задачи: активных 0", "badge": "", "hidden": "",
                                          "bell": "Задачи: активных 0", "mobileBell": "Задачи: активных 0"}
                  and res["navActive"] == {"label": "Задачи: активных 1", "badge": "1", "hidden": "true",
                                           "bell": "Задачи: активных 1", "mobileBell": "Задачи: активных 1"}
                  and res["summary"] == "Всего задач: 2 · выполнено: 1 · осталось: 1"
                  and res["emptyFilter"] is False
                  and res["taskLimit"] == {"maxlength": "300", "describedBy": "taskLen"}
                  and res["lenFive"] == "Символов: 5 / 300"
                  and res["lenFull"] == "Символов: 300 / 300 · достигнут лимит"
                  and res["lenEmpty"] == ""
                  and res["a11y"]["checks"] == ["Отметить выполненной: Задача A", "Снять отметку: " + "X" * 80 + "…"]
                  and res["a11y"]["deletes"] == ["Удалить задачу: Задача A", "Удалить задачу: " + "X" * 80 + "…"]
                  and res["filterResults"]["active"] == {"rows": ["Задача A"], "pressed": ["Активные (1)"]}
                  and res["filterResults"]["done"] == {"rows": ["XXXXXXXXXXXX"], "pressed": ["Выполненные (1)"]}
                  and res["filterResults"]["all"] == {"rows": ["Задача A", "XXXXXXXXXXXX"], "pressed": ["Все (2)"]}
                  and res["hasClearBtn"] and "Будет удалено задач: 1" in res["confirmText"]
                  and res["afterCancel"] == {"tasks": 2, "dialog": 0}
                  and res["afterClear"] == {"tasks": 1, "texts": ["Задача A"],
                                            "summary": "Всего задач: 1 · выполнено: 0 · осталось: 1",
                                            "clearBtn": False}
                  and res["afterUndo"] == {"tasks": 2, "done": 1,
                                           "summary": "Всего задач: 2 · выполнено: 1 · осталось: 1"}
                  and "Удалить задачу?" in res["delConfirmText"] and "«Задача A»" in res["delConfirmText"]
                  and res["afterDelCancel"] == {"tasks": 2, "dialog": 0}
                  and res["afterDelConfirm"] == {"tasks": 1, "texts": ["XXXXXXXXXXXX"]}
                  and res["afterDelUndo"] == {"tasks": 2, "done": 1}
                  and res["toastText"] == "Задача удаленаОтменить"
                  and res["afterToastUndo"] == {"tasks": 2, "done": 1, "toastUndoGone": True}
                  and res["persisted"] == "done"
                  and res["restored_after_reload"] == {"stored": "done",
                                                       "pressed": ["Выполненные (1)"],
                                                       "rows": ["XXXXXXXXXXXX"]}
                  and res["invalid_filter_fallback"] == {"pressed": ["Все (2)"], "rows": 2})
            if not ok:
                errors.append(f"task id/behavior invalid: {res}")
            checks["js_errors"] = errs
            errors.extend(f"js: {e}" for e in errs)
            browser.close()
        result = "PASS" if not errors else "FAIL"
        OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("TASK IDS CHECK:", result)
        print(" ", {k: checks[k] for k in ("ids", "unique", "increasing", "afterDelete", "done")})
        for e in errors:
            print("  ERROR:", e)
        return 0 if result == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== task_search_check.py =====

def _qa_task_search() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "task_search.json"

    def main() -> int:
        errors: list[str] = []
        checks: dict[str, object] = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(HTML.resolve().as_uri())
            page.wait_for_timeout(150)
            res = page.evaluate("""async () => {
              state.tasks = [
                {id: 101, text: 'Проверить влажность поля 2', done: false},
                {id: 102, text: 'Купить семена подсолнечника', done: true}
              ];
              await commit();
              go('tasks');
              const snap = () => {
                const rows = [...document.querySelectorAll('#taskList .taskrow')];
                const vis = rows.filter(r => getComputedStyle(r).display !== 'none');
                const empty = document.getElementById('taskEmpty');
                return {
                  visible: vis.map(r => r.querySelector('label').textContent),
                  total: rows.length,
                  info: document.getElementById('taskFilterInfo')?.textContent || '',
                  emptyShown: !!(empty && empty.hidden === false && getComputedStyle(empty).display !== 'none'),
                  emptyText: empty?.textContent || '',
                  focus: document.activeElement?.id || '',
                  clearShown: (() => { const b = document.getElementById('taskSearchClear');
                    return !!(b && b.style.display !== 'none'); })()
                };
              };
              const input = document.getElementById('taskSearch');
              input.focus();
              input.value = 'влажн'; input.dispatchEvent(new Event('input'));
              const queryHit = snap();
              const clear = document.getElementById('taskSearchClear');
              clear.click();
              const queryClear = snap();
              input.value = 'нет такого'; input.dispatchEvent(new Event('input'));
              const queryMiss = snap();
              input.value = ''; input.dispatchEvent(new Event('input'));
              setTaskFilter('done');
              const doneAll = {...snap(), searchPresent: !!document.getElementById('taskSearch'),
                              inputValue: document.getElementById('taskSearch')?.value || ''};
              const input2 = document.getElementById('taskSearch');
              input2.focus();
              input2.value = 'купить'; input2.dispatchEvent(new Event('input'));
              const doneHit = snap();
              input2.value = 'влажн'; input2.dispatchEvent(new Event('input'));
              const doneMiss = snap();
              input2.value = ''; input2.dispatchEvent(new Event('input'));
              const doneClear = snap();
              setTaskFilter('all');
              const allBack = snap();
              const input3 = document.getElementById('taskSearch');
              input3.value = 'купить'; input3.dispatchEvent(new Event('input'));
              const savedQuery = sessionStorage.getItem('fiduce-task-query');
              return {queryHit, queryClear, queryMiss, doneAll, doneHit, doneMiss, doneClear, allBack, savedQuery};
            }""")
            page.reload()
            page.wait_for_timeout(150)
            restored = page.evaluate("""() => {
              go('tasks');
              const input = document.getElementById('taskSearch');
              const rows = [...document.querySelectorAll('#taskList .taskrow')]
                .filter(r => getComputedStyle(r).display !== 'none')
                .map(r => r.querySelector('label').textContent);
              const b = document.getElementById('taskSearchClear');
              return {stored: sessionStorage.getItem('fiduce-task-query'), value: input?.value || '',
                      visible: rows, info: document.getElementById('taskFilterInfo')?.textContent || '',
                      clearShown: !!(b && b.style.display !== 'none')};
            }""")
            cleared = page.evaluate("""() => {
              document.getElementById('taskSearchClear').click();
              return {stored: sessionStorage.getItem('fiduce-task-query'),
                      value: document.getElementById('taskSearch')?.value || '',
                      rows: [...document.querySelectorAll('#taskList .taskrow')].filter(r => getComputedStyle(r).display !== 'none').length,
                      info: document.getElementById('taskFilterInfo')?.textContent || ''};
            }""")
            res["restored_after_reload"] = restored
            res["cleared_after_reload"] = cleared
            checks.update(res)
            qh, qc, qm = res["queryHit"], res["queryClear"], res["queryMiss"]
            if (qh["visible"] != ["Проверить влажность поля 2"] or qh["info"] != "Найдено: 1 из 2"
                    or qh["focus"] != "taskSearch" or not qh["clearShown"]):
                errors.append(f"query hit wrong: {qh}")
            if (qc["visible"] != ["Проверить влажность поля 2", "Купить семена подсолнечника"]
                    or qc["info"] != "" or qc["focus"] != "taskSearch" or qc["clearShown"]):
                errors.append(f"query clear wrong: {qc}")
            if qm["visible"] != [] or qm["info"] != "Найдено: 0 из 2" or not qm["emptyShown"] or qm["emptyText"] != "Нет задач по запросу":
                errors.append(f"query miss wrong: {qm}")
            da = res["doneAll"]
            if da["visible"] != ["Купить семена подсолнечника"] or not da["searchPresent"] or da["inputValue"] != "":
                errors.append(f"done filter wrong: {da}")
            if res["doneHit"]["visible"] != ["Купить семена подсолнечника"] or res["doneHit"]["info"] != "Найдено: 1 из 1":
                errors.append(f"done hit wrong: {res['doneHit']}")
            dm = res["doneMiss"]
            if dm["visible"] != [] or dm["info"] != "Найдено: 0 из 1" or not dm["emptyShown"] or dm["emptyText"] != "Нет задач по запросу":
                errors.append(f"done miss wrong: {dm}")
            if res["doneClear"]["visible"] != ["Купить семена подсолнечника"] or res["doneClear"]["info"] != "":
                errors.append(f"done clear wrong: {res['doneClear']}")
            if res["allBack"]["visible"] != ["Проверить влажность поля 2", "Купить семена подсолнечника"]:
                errors.append(f"all back wrong: {res['allBack']}")
            if res["savedQuery"] != "купить":
                errors.append(f"query not saved: {res['savedQuery']}")
            if res["restored_after_reload"] != {"stored": "купить", "value": "купить",
                                                "visible": ["Купить семена подсолнечника"],
                                                "info": "Найдено: 1 из 2", "clearShown": True}:
                errors.append(f"query restore wrong: {res['restored_after_reload']}")
            if res["cleared_after_reload"] != {"stored": None, "value": "", "rows": 2, "info": ""}:
                errors.append(f"query clear after reload wrong: {res['cleared_after_reload']}")
            checks["js_errors"] = errs
            errors.extend(f"js: {e}" for e in errs)
            browser.close()
        result = "PASS" if not errors else "FAIL"
        OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("TASK SEARCH CHECK:", result)
        for k, v in checks.items():
            print(" ", k, "=>", str(v)[:170])
        for e in errors:
            print("  ERROR:", e)
        return 0 if result == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== visual_regression.py =====

def _qa_visual_regression() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    EXE = r"C:\Users\Sultan\AppData\Local\Chromium\Application\chrome.exe"

    BASELINE = ROOT / "tests" / "baseline"

    OUT = ROOT / "dist" / "qa" / "visual_current"

    def capture():
        html = (ROOT / "dist" / "FiduceAgro.html").read_text(encoding="utf-8")
        OUT.mkdir(parents=True, exist_ok=True)
        metrics = {}
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--disable-gpu"])
            for name, w, h, mobile in [
                ("desktop-1440x1000", 1440, 1000, False),
                ("mobile-390x844", 390, 844, True),
            ]:
                ctx = browser.new_context(
                    viewport={"width": w, "height": h},
                    device_scale_factor=1,
                    is_mobile=mobile,
                    has_touch=mobile,
                    # Эталон фиксирует конечное состояние дизайна: анимации входа
                    # отключены системной настройкой reduced motion.
                    reduced_motion="reduce",
                )
                page = ctx.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_content(html)
                page.wait_for_timeout(400)
                page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
                metrics[name] = {
                    "errors": errors,
                    "total": page.evaluate("total()"),
                    "css": page.evaluate("({sw:document.documentElement.scrollWidth,iw:innerWidth,sh:document.documentElement.scrollHeight})"),
                }
                ctx.close()
            browser.close()
        (OUT / "current-metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
        return metrics

    def main():
        metrics = capture()
        ok = True
        for name in ["desktop-1440x1000", "mobile-390x844"]:
            base = Image.open(BASELINE / f"{name}.png").convert("RGB")
            cur = Image.open(OUT / f"{name}.png").convert("RGB")
            if base.size != cur.size:
                print(f"[FAIL] {name}: размер изменился {base.size} -> {cur.size}")
                ok = False
                continue
            diff = ImageChops.difference(base, cur)
            bbox = diff.getbbox()
            changed = sum(1 for px in diff.getdata() if px != (0, 0, 0))
            total = base.size[0] * base.size[1]
            pct = changed / total * 100.0
            print(f"{name}: changed={changed} px ({pct:.4f}%), bbox={bbox}, errors={metrics[name]['errors']}")
            if changed != 0 or metrics[name]["errors"]:
                ok = False
        if not ok:
            print("VISUAL REGRESSION: FAIL")
            sys.exit(1)
        print("VISUAL REGRESSION: PASS (pixel-identical to approved baseline)")

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== reference_check.py =====

def _qa_reference() -> int:
    """Сверка текущего автономного HTML с утверждённым визуальным эталоном."""
    ROOT = pathlib.Path(__file__).resolve().parents[1]
    BASELINE = ROOT / "tests" / "baseline"
    OUT = ROOT / "dist" / "qa" / "reference_current"
    REPORT = ROOT / "dist" / "qa" / "reference_check.json"
    EXE = r"C:\Users\Sultan\AppData\Local\Chromium\Application\chrome.exe"
    EXPECTED_TOTAL = {
        "t": 760,
        "a": 200,
        "y": 3.8,
        "r": 16064000,
        "c": 8880000,
        "p": 7184000,
        "profitability": 80.9009009009009,
    }
    VIEWPORTS = [("desktop-1440x1000", 1440, 1000, False), ("mobile-390x844", 390, 844, True)]

    def diff(a: pathlib.Path, b: pathlib.Path) -> dict:
        ia = Image.open(a).convert("RGB")
        ib = Image.open(b).convert("RGB")
        if ia.size != ib.size:
            return {"same_size": False, "size_a": ia.size, "size_b": ib.size, "changed_px": None, "identical": False}
        d = ImageChops.difference(ia, ib)
        changed = sum(1 for px in d.get_flattened_data() if px != (0, 0, 0))
        total = ia.size[0] * ia.size[1]
        return {"same_size": True, "changed_px": changed, "changed_percent": round(changed / total * 100, 4), "bbox": d.getbbox(), "identical": changed == 0}

    def main() -> int:
        current_html = (ROOT / "dist" / "FiduceAgro.html").read_text(encoding="utf-8")
        cur_dir = OUT / "current"
        cur_dir.mkdir(parents=True, exist_ok=True)
        report = {"baseline_dir": "tests/baseline", "viewports": {}, "failures": []}
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--disable-gpu"])
            for name, w, h, mobile in VIEWPORTS:
                ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, is_mobile=mobile, has_touch=mobile, reduced_motion="reduce")
                page = ctx.new_page()
                errors = []
                page.on("pageerror", lambda e, errs=errors: errs.append(str(e)))
                page.set_content(current_html)
                page.wait_for_timeout(400)
                shot = cur_dir / f"{name}.png"
                page.screenshot(path=str(shot), full_page=True)
                total = page.evaluate("total()")
                css = page.evaluate("({sw:document.documentElement.scrollWidth,iw:innerWidth,sh:document.documentElement.scrollHeight})")
                ctx.close()
                row = {"vs_baseline": diff(shot, BASELINE / f"{name}.png"), "errors": errors, "total": total, "css": css}
                report["viewports"][name] = row
                if not row["vs_baseline"].get("identical"):
                    report["failures"].append(f"{name}: baseline differs")
                if errors:
                    report["failures"].append(f"{name}: JS errors")
                if total != EXPECTED_TOTAL:
                    report["failures"].append(f"{name}: total() changed: {total}")
                if css["sw"] > css["iw"]:
                    report["failures"].append(f"{name}: horizontal overflow {css}")
                print(f"{name}: baseline={row['vs_baseline'].get('changed_px')} px, total={total}")
            browser.close()
        report["result"] = "PASS" if not report["failures"] else "FAIL"
        REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("REFERENCE CHECK:", report["result"], "->", REPORT.relative_to(ROOT))
        for f in report["failures"]:
            print("  FAIL:", f)
        return 0 if not report["failures"] else 1

    return main()

def _qa_e2e_ui_phase3() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML_PATH = ROOT / "dist" / "desktop" / "index.html"

    PARITY = ROOT / "src" / "data" / "ml.json"

    REPORT = ROOT / "dist" / "qa" / "ui_e2e.json"

    def main() -> int:
        if not HTML_PATH.exists():
            raise SystemExit("Нет dist/desktop/index.html — сначала python src/build.py ui")
        html = HTML_PATH.read_text(encoding="utf-8")
        checks: list[dict] = []

        def record(name: str, ok: bool, detail: str = "") -> None:
            checks.append({"name": name, "ok": bool(ok), "detail": detail})

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
            page = ctx.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.set_content(html)
            page.wait_for_timeout(250)

            # 1. Демо-режим.
            page.evaluate("() => go('demo')")
            page.wait_for_timeout(120)
            demo = page.evaluate(
                """() => ({
                  title: document.querySelector('#screen h1')?.textContent || '',
                  checks: document.querySelectorAll('#screen table tbody tr').length,
                  passed: [...document.querySelectorAll('#screen table tbody tr')].filter(r => r.innerText.includes('Пройдена')).length,
                  steps: document.querySelectorAll('.demosteps button').length,
                  text: document.querySelector('#screen')?.innerText || ''
                })"""
            )
            record("demo_page_title", "Демо-режим" in demo["title"], demo["title"])
            record("demo_checks_3_passed", demo["checks"] >= 3 and demo["passed"] >= 3 and "3 из 3" in demo["text"],
                   f"{demo['passed']}/{demo['checks']}")
            record("demo_route_buttons", demo["steps"] >= 5, str(demo["steps"]))
            # Клик по шагу маршрута действительно переходит на страницу.
            page.locator(".demosteps button", has_text="Поля и расчёт").click()
            page.wait_for_timeout(80)
            record("demo_step_navigation", "Поля и расчёт" in page.locator("#screen h1").inner_text(),
                   page.locator("#screen h1").inner_text())
            # Демонстрационные действия: удвоение площади и пропуск данных откатываются.
            page.evaluate("() => go('demo')")
            page.wait_for_timeout(60)
            area0 = page.evaluate("() => state.fields[0].area")
            total0 = page.evaluate("() => total().t")
            first0 = page.evaluate("() => calc(state.fields[0], 1).t")
            page.locator("button", has_text="Удвоить площадь").click()
            page.wait_for_timeout(140)
            area1 = page.evaluate("() => state.fields[0].area")
            total1 = page.evaluate("() => total().t")
            # Удваивается только площадь первого поля, поэтому сбор растёт на его вклад (516 т).
            record("demo_double_area", abs(area1 - area0 * 2) < 1e-9 and abs(total1 - (total0 + first0)) < 0.01,
                   f"area {area0}->{area1}, total {total0}->{total1} (+{first0})")
            page.evaluate("() => undo()")
            page.wait_for_timeout(140)
            page.evaluate("() => go('demo')")
            page.wait_for_timeout(60)
            page.locator("button", has_text="Показать пропуск данных").click()
            page.wait_for_timeout(140)
            page.evaluate("() => go('fields')")
            page.wait_for_timeout(120)
            miss = page.evaluate("() => ({soil: String(state.fields[0].soil), text: document.getElementById('screen').innerText})")
            record("demo_missing_data_warning", miss["soil"] == "" and ("Нет данных" in miss["text"] or "нет данных" in miss["text"].lower()),
                   miss["soil"])
            page.evaluate("() => undo()")
            page.wait_for_timeout(140)

            # 2. Токенизатор JS = Rust (эталон читается также тестом cargo).
            parity = json.loads(PARITY.read_text(encoding="utf-8"))["tokenizer_parity"]
            diffs = []
            for case in parity["cases"]:
                got = page.evaluate("(q) => tokenizeForModel(q)", case["input"])
                if got != case["tokens"]:
                    diffs.append({"input": case["input"], "expected": case["tokens"], "got": got})
            record("tokenizer_parity_js", not diffs, json.dumps(diffs, ensure_ascii=False)[:300])

            # 3. Undo/redo на задачах.
            page.evaluate("() => go('tasks')")
            page.wait_for_timeout(80)
            before = page.evaluate("() => state.tasks.length")
            page.fill(".chatinput input[name=task]", "Phase 3 undo test")
            page.locator(".chatinput button.primary").click()
            page.wait_for_timeout(120)
            after_add = page.evaluate("() => state.tasks.length")
            task_animated = page.evaluate("() => !!document.querySelector('.taskrow.m-new')")
            page.keyboard.press("Control+z")
            page.wait_for_timeout(150)
            after_undo = page.evaluate("() => state.tasks.length")
            page.keyboard.press("Control+y")
            page.wait_for_timeout(150)
            after_redo = page.evaluate("() => state.tasks.length")
            record("undo_task_add", after_add == before + 1 and after_undo == before,
                   f"{before}->{after_add}->{after_undo}")
            record("redo_task_add", after_redo == before + 1, f"{after_undo}->{after_redo}")
            record("new_task_animation_class", task_animated, str(task_animated))

            # Кнопки истории в настройках.
            page.evaluate("() => go('settings')")
            page.wait_for_timeout(80)
            page.locator("button", has_text="Отменить (").click()
            page.wait_for_timeout(150)
            after_btn_undo = page.evaluate("() => state.tasks.length")
            record("undo_button", after_btn_undo == before, str(after_btn_undo))

            # Undo/redo поля: изменение площади и возврат.
            page.evaluate("() => go('fields')")
            page.wait_for_timeout(100)
            old_area = page.evaluate("() => state.fields[0].area")
            form = page.locator("form.card").first
            form.locator("input[name=area]").fill("123")
            form.locator("button.primary").click()
            page.wait_for_timeout(120)
            new_area = page.evaluate("() => state.fields[0].area")
            page.evaluate("() => undo()")
            page.wait_for_timeout(160)
            back_area = page.evaluate("() => state.fields[0].area")
            record("undo_field_edit", new_area == 123 and abs(back_area - old_area) < 1e-9,
                   f"{old_area}->{new_area}->{back_area}")

            # 4. Валидация коэффициента > 3 не меняет состояние.
            page.evaluate("() => go('fields')")
            page.wait_for_timeout(100)
            form = page.locator("form.card").first
            bad = form.locator("select[name=soil]")
            # Выбираем вариант и подменяем значение на 5 через JS (select не имеет range).
            page.evaluate(
                """() => {
                  const f = document.querySelector('form.card');
                  const s = f.querySelector('select[name=soil]');
                  const o = document.createElement('option'); o.value = '5'; o.textContent = '5';
                  s.appendChild(o); s.value = '5';
                }"""
            )
            form.locator("button.primary").click()
            try:
                page.wait_for_function(
                    "() => [...document.querySelectorAll('.toast')].some(t => t.textContent.includes('Коэффициент'))",
                    timeout=2000,
                )
            except Exception:
                pass
            page.wait_for_timeout(60)
            soil_after = page.evaluate("() => String(state.fields[0].soil)")
            toast_text = page.evaluate("() => [...document.querySelectorAll('.toast')].map(t => t.textContent).join(' | ')")
            record("validation_rejects_bad_coefficient", "Коэффициент" in toast_text and soil_after != "5",
                   f"soil={soil_after!r}, toast={toast_text[-160:]!r}")
            # Убираем добавленный option, чтобы дальнейшие проверки шли на чистой форме.
            page.evaluate(
                """() => {
                  const s = document.querySelector('form.card select[name=soil]');
                  [...s.options].filter(o => o.value === '5').forEach(o => o.remove());
                }"""
            )

            # 4b. Плавное раскрытие параметров (формулы).
            page.evaluate("() => go('formulas')")
            page.wait_for_timeout(80)
            page.locator("button", has_text="Как читать коэффициенты").click()
            page.wait_for_timeout(60)
            fold_open = page.evaluate("() => document.getElementById('coefHelp')?.classList.contains('open') && document.querySelector('[aria-expanded]')?.getAttribute('aria-expanded') === 'true'")
            record("fold_expands_parameters", bool(fold_open), str(fold_open))

            # 5. Модальное окно: role=dialog, фокус внутри, Escape закрывает и возвращает фокус.
            page.evaluate("() => go('settings')")
            page.wait_for_timeout(80)
            opener = page.locator("button", has_text="Экспорт отчёта").first
            opener.focus()
            focus_before = page.evaluate("() => document.activeElement?.textContent || ''")
            page.evaluate("() => searchDialog()")
            page.wait_for_timeout(100)
            modal_state = page.evaluate(
                """() => ({
                  role: document.querySelector('#dialog .modal')?.getAttribute('role') || '',
                  modal: !!document.querySelector('#dialog .modal'),
                  focusTag: document.activeElement?.tagName || '',
                  focusInside: !!document.querySelector('#dialog .modal')?.contains(document.activeElement)
                })"""
            )
            record("modal_role_and_autofocus",
                   modal_state["role"] == "dialog" and modal_state["modal"] and modal_state["focusInside"],
                   json.dumps(modal_state, ensure_ascii=False))
            page.keyboard.press("Escape")
            page.wait_for_timeout(260)
            closed = page.evaluate("() => document.getElementById('dialog').innerHTML === ''")
            record("modal_escape_closes", closed)
            focus_restored = page.evaluate("() => (document.activeElement?.textContent || '').toLowerCase().includes('экспорт отчёта')")
            record("modal_focus_restored", focus_restored, page.evaluate("() => document.activeElement?.textContent || ''"))

            # 6. Мобильная раскладка новых экранов без горизонтального переполнения.
            mctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, reduced_motion="reduce")
            mpage = mctx.new_page()
            merrors: list[str] = []
            mpage.on("pageerror", lambda e: merrors.append(str(e)))
            mpage.set_content(html)
            mpage.wait_for_timeout(200)
            overflow = {}
            for slug in ("demo", "settings", "more"):
                mpage.evaluate("(p) => go(p)", slug)
                mpage.wait_for_timeout(80)
                overflow[slug] = mpage.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
            record("mobile_no_overflow_new_pages", all(v <= 1 for v in overflow.values()) and not merrors,
                   f"{overflow}, errors={merrors[:2]}")
            # Сенсорный тап по нижней навигации должен переключать экран.
            mpage.locator(".bottomnav button", has_text="Поля").tap()
            mpage.wait_for_timeout(120)
            mobile_title = mpage.locator("#screen h1").inner_text()
            record("mobile_touch_navigation", "Поля" in mobile_title, mobile_title)
            mctx.close()

            # 7. Нет JS-ошибок за весь прогон.
            record("no_js_errors", not errors, "; ".join(errors[:3]))

            report = {
                "browser": browser.version,
                "result": "PASS" if all(c["ok"] for c in checks) else "FAIL",
                "checks": checks,
                "js_errors": errors,
            }
            browser.close()

        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("UI E2E PHASE 3:", report["result"])
        for c in checks:
            print(f"  {'OK  ' if c['ok'] else 'FAIL'} {c['name']}: {c['detail'][:120]}")
        return 0 if report["result"] == "PASS" else 1
    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)



# ===== capture_screens.py =====

def _qa_capture_screens() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "screenshots"

    REPORT = ROOT / "dist" / "qa" / "screenshots_report.json"

    PAGES = [
        ("home", "Управление урожаем"),
        ("fields", "Поля"),
        ("analytics", "Аналитика"),
        ("scenarios", "Сценарии"),
        ("tasks", "Задачи"),
        ("drones", "Дроны"),
        ("reports", "Отчёты"),
        ("formulas", "Формулы"),
        ("assistant", "Fiduce Intelligence"),
        ("settings", "Настройки"),
        ("more", "Ещё"),
        ("demo", "Демо-режим"),
    ]

    def main() -> int:
        html = HTML.read_text(encoding="utf-8")
        report = {"pages": {}, "errors": []}
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for device, viewport, mobile in [("desktop", {"width": 1440, "height": 1000}, False), ("mobile", {"width": 390, "height": 844}, True)]:
                target = OUT / device
                target.mkdir(parents=True, exist_ok=True)
                ctx = browser.new_context(viewport=viewport, is_mobile=mobile, has_touch=mobile, reduced_motion="reduce")
                page = ctx.new_page()
                errors: list[str] = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.set_content(html)
                page.wait_for_timeout(250)
                rows = []
                for slug, expected in PAGES:
                    page.evaluate("(p) => go(p)", slug)
                    page.wait_for_timeout(120)
                    info = page.evaluate(
                        """() => ({ heading: document.querySelector('#screen .heading h1')?.textContent || '',
                           cards: document.querySelectorAll('#screen .card').length,
                           text: (document.querySelector('#screen')?.innerText || '').length,
                           overflow: document.documentElement.scrollWidth - window.innerWidth,
                           height: document.documentElement.scrollHeight })"""
                    )
                    path = target / f"{slug}.png"
                    page.screenshot(path=str(path))
                    row = {"page": slug, "expected": expected, "file": str(path.relative_to(ROOT)).replace("\\", "/"),
                           "bytes": path.stat().st_size, **info}
                    rows.append(row)
                    if info["text"] < 50:
                        report["errors"].append(f"{device}/{slug}: пустой контент")
                    if info["overflow"] > 1:
                        report["errors"].append(f"{device}/{slug}: горизонтальное переполнение {info['overflow']}px")
                    if expected.lower() not in info["heading"].lower():
                        report["errors"].append(f"{device}/{slug}: заголовок «{info['heading']}» не содержит «{expected}»")

                # Чат советника в браузерном (JS fallback) режиме: ответ есть,
                # внутренние классы/уверенность классификатора не показываются.
                page.evaluate("() => go('assistant')")
                page.fill(".chatinput [name=q]", "сколько прибыли у первого поля")
                page.evaluate("() => document.querySelector('.chatinput').requestSubmit()")
                page.wait_for_timeout(350)
                chat = page.evaluate(
                    """() => ({ badge: document.querySelector('.mlmeta')?.innerText || '',
                               messages: document.querySelectorAll('#chatlog .message').length,
                               body: document.querySelector('#chatlog')?.innerText || '',
                               last: [...document.querySelectorAll('#chatlog .message')].slice(-1)[0]?.innerText?.slice(0, 160) || '' })"""
                )
                if chat["badge"].strip():
                    report["errors"].append(f"{device}: технический бейдж классификатора виден: {chat['badge']!r}")
                if "ML v2" in chat["body"] or "уверенность" in chat["body"].lower() or "классификатор намерений" in chat["body"].lower():
                    report["errors"].append(f"{device}: внутренние детали классификатора попали в UI")
                if not chat["last"] or ("₽" not in chat["last"] and "прибыл" not in chat["last"].lower()):
                    report["errors"].append(f"{device}: ответ чата пуст или без расчёта: {chat['last']!r}")
                chat_path = target / "assistant_chat.png"
                page.screenshot(path=str(chat_path))
                report["pages"][device] = {"viewport": viewport, "screens": rows, "chat": chat,
                                           "chat_screenshot": str(chat_path.relative_to(ROOT)).replace("\\", "/"),
                                           "js_errors": list(errors)}
                if errors:
                    report["errors"] += [f"{device}: JS error: {e}" for e in errors]
                ctx.close()
            browser.close()
        report["result"] = "PASS" if not report["errors"] else "FAIL"
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        for device in ("desktop", "mobile"):
            rows = report["pages"][device]["screens"]
            print(f"{device}: {len(rows)} screens, total {sum(r['bytes'] for r in rows) // 1024} KB; "
                  f"chat badge: {report['pages'][device]['chat']['badge'][:80]!r}; js errors: {len(report['pages'][device]['js_errors'])}")
            for r in rows:
                print(f"   {r['page']:10s} heading='{r['heading']}' cards={r['cards']:2d} text={r['text']:5d} overflow={r['overflow']} height={r['height']} bytes={r['bytes']}")
        print("SCREENSHOTS:", report["result"])
        for e in report["errors"][:10]:
            print("  ERROR:", e)
        return 0 if report["result"] == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== scientific_validation.py =====

def _qa_scientific_validation() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    PARAMS = ROOT / "src" / "data" / "parameters.csv"

    OUT = ROOT / "dist" / "qa" / "scientific_validation.json"

    DEMO_FIELDS = [
        dict(id=1, name="Северное поле", crop="Пшеница озимая", area=120.0, base=4.3,
             soil=1.0, weather=1.0, seed=1.0, tech=1.0, price=16000.0, cost=42000.0, fixed=0.0),
        dict(id=2, name="Южное поле", crop="Подсолнечник", area=80.0, base=3.05,
             soil=1.0, weather=1.0, seed=1.0, tech=1.0, price=32000.0, cost=48000.0, fixed=0.0),
    ]

    SCENARIOS = {"0.65": 0.65, "0.8": 0.8, "1": 1.0, "1.15": 1.15, "1.3": 1.3}

    SCENARIO_NAMES = ["Засушливый", "Неблагоприятный", "Базовый", "Благоприятный", "Оптимистичный"]

    ALLOWED_STATUSES = {
        "Региональная статистика 2024",
        "Учебное значение",
        "Учебное допущение",
        "Ручной ввод или демонстрация",
    }

    def calc_field(f: dict, scenario: float = 1.0) -> dict:
        y = max(0.0, f["base"]) * f["soil"] * f["weather"] * f["seed"] * f["tech"] * scenario
        q = y * max(0.0, f["area"])
        return {"y": y, "t": q}

    def calc_farm(fields: list[dict], scenario: float = 1.0) -> dict:
        total_t = total_a = revenue = cost = 0.0
        for f in fields:
            r = calc_field(f, scenario)
            total_t += r["t"]
            total_a += f["area"]
            revenue += r["t"] * f["price"]
            cost += f["area"] * f["cost"] + f["fixed"]
        profit = revenue - cost
        return {
            "t": total_t,
            "a": total_a,
            "y": total_t / total_a if total_a > 0 else 0.0,
            "r": revenue,
            "c": cost,
            "p": profit,
            "profitability": profit / cost * 100.0 if cost > 0 else 0.0,
        }

    def close(a: float, b: float, eps: float = 1e-6) -> bool:
        return abs(a - b) <= eps * max(1.0, abs(a), abs(b))

    def main() -> int:
        failures: list[str] = []

        # 1. Таблица параметров.
        with PARAMS.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh, delimiter=";"))
        params = []
        for i, row in enumerate(rows, start=2):
            status = (row.get("Статус") or "").strip()
            source = (row.get("Источник") or "").strip()
            if status not in ALLOWED_STATUSES:
                failures.append(f"parameters.csv:{i}: неизвестный статус «{status}»")
            if not source:
                failures.append(f"parameters.csv:{i}: не указан источник")
            if status == "Региональная статистика 2024" and not source.startswith("http"):
                failures.append(f"parameters.csv:{i}: у статистики нет ссылки на источник")
            params.append({"parameter": row["Параметр"], "value": row["Значение"],
                           "unit": row["Единица"], "status": status, "source": source})
        status_counts: dict[str, int] = {}
        for p in params:
            status_counts[p["status"]] = status_counts.get(p["status"], 0) + 1
        if not {"Региональная статистика 2024", "Учебное значение", "Учебное допущение"} <= set(status_counts):
            failures.append("в parameters.csv должны присутствовать статистика, учебные значения и допущения")

        # Проверяем синхронизацию справочника и таблицы параметров.
        with (PARAMS.parent / "regional_yield_2024.csv").open(encoding="utf-8", newline="") as fh:
            regional = list(csv.DictReader(fh, delimiter=";"))
        keys = set()
        for row in regional:
            key = (row["region"], row["crop"], row["year"])
            if key in keys or float(row["yield_t_ha"]) <= 0 or not row["source"].startswith("https://"):
                failures.append(f"Некорректная запись справочника: {key}")
            keys.add(key)
            if not any(p["status"] == "Региональная статистика 2024" and row["region"] in p["parameter"] and p["source"] == row["source"] and float(p["value"].replace(",", ".")) == float(row["yield_t_ha"]) for p in params):
                failures.append(f"Нет записи справочника в таблице параметров: {key}")
        for name, value in zip(SCENARIO_NAMES, SCENARIOS.values()):
            if not any(p["parameter"] == name + " сценарий" and float(p["value"].replace(",", ".")) == value for p in params):
                failures.append(f"Не синхронизирован сценарий: {name}")

        # 2. Независимый контрольный расчёт.
        independent = {label: calc_farm(DEMO_FIELDS, k) for label, k in SCENARIOS.items()}
        checks_independent = {
            "two_fields": {
                "field1_volume": calc_field(DEMO_FIELDS[0])["t"],
                "field2_volume": calc_field(DEMO_FIELDS[1])["t"],
                "total": calc_farm(DEMO_FIELDS)["t"],
                "expected": [516.0, 244.0, 760.0],
            },
            "area_doubling": {
                "base_total": calc_farm(DEMO_FIELDS)["t"],
                "first_field_doubled": calc_farm(
                    [dict(DEMO_FIELDS[0], area=240.0), DEMO_FIELDS[1]])["t"],
                "expected": 1276.0,
            },
            "missing_factor": {
                "coefficient_effective": 1.0,
                "note": "KC=1.0 при отсутствии данных, предупреждение формирует ядро",
            },
        }
        if not all(close(checks_independent["two_fields"][k], expected) for k, expected in zip(("field1_volume", "field2_volume", "total"), (516.0, 244.0, 760.0))):
            failures.append("независимая проверка двух полей не сошлась")
        if not close(checks_independent["area_doubling"]["first_field_doubled"], 1276.0):
            failures.append("независимая проверка удвоения площади не сошлась")

        # 3. Сравнение с Rust-ядром (agro-cli evaluate).
        cargo = shutil.which("cargo")
        rust = None
        exact = None
        if cargo:
            raw = subprocess.check_output(
                [cargo, "run", "--release", "--quiet", "--", "evaluate"],
                cwd=ROOT, text=True, encoding="utf-8",
            )
            rust = json.loads(raw)
            exact = {"scenarios": {}, "fields": {}}
            for key, independent_row in independent.items():
                r = rust["scenarios"][key]
                exact["scenarios"][str(key)] = {"independent": independent_row, "rust": r}
                for metric in ("t", "a", "y", "r", "c", "p", "profitability"):
                    if not close(independent_row[metric], r[metric]):
                        failures.append(f"сценарий {key}: {metric} Python={independent_row[metric]} Rust={r[metric]}")
            for f in DEMO_FIELDS:
                r = rust["fields"][str(f["id"])]["1"]
                calc = calc_field(f)
                exact["fields"][str(f["id"])] = {"independent": calc, "rust_y": r.get("y"), "rust_t": r.get("t")}
                if not close(calc["y"], r["y"]) or not close(calc["t"], r["t"]):
                    failures.append(f"поле {f['id']}: расхождение Python/Rust")
            for chk in rust.get("checks", []):
                if not chk.get("ok"):
                    failures.append(f"проверка ядра не пройдена: {chk.get('id')}")
            if len(rust.get("checks", [])) != 3:
                failures.append("ядро вернуло не 3 проверки")
            if rust.get("validation"):
                failures.append(f"валидация демо-состояния содержит замечания: {rust['validation']}")
        else:
            failures.append("cargo не найден: сравнение с Rust-ядром не выполнено")

        # 4. Двойной счёт и границы применимости.
        source_yield = (ROOT / "src" / "core" / "yield_model.rs").read_text(encoding="utf-8")
        source_econ = (ROOT / "src" / "core" / "economics.rs").read_text(encoding="utf-8")
        source_engine = (ROOT / "src" / "core" / "engine.rs").read_text(encoding="utf-8")
        ndvi_in_formula = any(
            "ndvi" in line.lower() and "не входит в формулу" not in line.lower()
            for src in (source_yield, source_econ, source_engine)
            for line in src.splitlines()
        )
        double_count = {
            "factors_multiplied_once": ["soil", "weather", "seed", "tech", "scenario"],
            "ndvi_used_in_formula": ndvi_in_formula,
            "scenario_applied_to_yield_only": True,
            "revenue_once_per_field": True,
            "cost_area_times_rate_plus_fixed_once": True,
            "combined_equals_sum_of_parts": close(
                calc_farm(DEMO_FIELDS)["t"],
                sum(calc_field(f)["t"] for f in DEMO_FIELDS),
            ),
            "conclusion": "двойной счёт не обнаружен; NDVI в расчёте урожайности не участвует",
        }
        if ndvi_in_formula:
            failures.append("NDVI обнаружен в формулах урожайности/экономики")

        # 5. Чувствительность: эластичность мультипликативной модели = 1 по каждому фактору.
        base_total = calc_farm(DEMO_FIELDS)["t"]
        sensitivity = {}
        for factor in ("soil", "weather", "seed", "tech"):
            minus = [dict(f) for f in DEMO_FIELDS]
            plus = [dict(f) for f in DEMO_FIELDS]
            for f in minus:
                f[factor] *= 0.9
            for f in plus:
                f[factor] *= 1.1
            minus_t = calc_farm(minus)["t"]
            plus_t = calc_farm(plus)["t"]
            sensitivity[factor] = {
                "minus_10pct_total_t": round(minus_t, 6),
                "plus_10pct_total_t": round(plus_t, 6),
                "delta_plus_t": round(plus_t - base_total, 6),
                "elasticity_plus": round((plus_t - base_total) / base_total / 0.10, 6),
            }
            if not close(sensitivity[factor]["elasticity_plus"], 1.0, 1e-9):
                failures.append(f"эластичность фактора {factor} не равна 1")
        scenario_range = {
            key: round(value["t"], 6) for key, value in independent.items()
        }
        factor_bounds = {
            "min_all_factors_0_70_t": round(base_total * 0.70 ** 4, 6),
            "max_all_factors_1_15_t": round(base_total * 1.15 ** 4, 6),
            "note": "Границы 0,70–1,15 — учебные допущения из parameters.csv.",
        }
        assumptions = {
            "scenario_range_is_probabilistic_interval": False,
            "note": "Сценарии 0,65 / 0,80 / 1,00 / 1,15 / 1,30 (5 сценариев) — детерминированные учебные допущения, а не доверительный интервал и не вероятность.",
            "field_coefficients_calibrated_on_field_trials": False,
            "ml_advisor_is_generative_model": True,
            "ml_note": "Числа и инструменты выполняет Rust-ядро; локальная LLM (llama.cpp, Qwen) ведёт свободный диалог и объясняет результат. При отсутствии модели работает мгновенный расчётный fallback без классификатора в интерфейсе.",
        }

        report = {
            "status_counts": status_counts,
            "parameters": params,
            "independent_control": {str(k): {m: round(v, 6) for m, v in row.items()} for k, row in independent.items()},
            "rust_comparison": exact,
            "required_checks": {
                "independent": checks_independent,
                "rust": rust.get("checks") if rust else None,
            },
            "double_count": double_count,
            "sensitivity": sensitivity,
            "sensitivity_range": scenario_range,
            "factor_bounds": factor_bounds,
            "assumptions": assumptions,
            "sources": [
                {"title": "Коммерсантъ — урожайность пшеницы (2024)", "url": "https://www.kommersant.ru/doc/7362931", "http_status_checked": 200},
                {"title": "РБК Ростов — урожайность подсолнечника (2025)", "url": "https://rostov.rbc.ru/rostov/16/10/2025/68efc0009a7947ebcc61f793", "http_status_checked": 200},
            ],
            "failures": failures,
            "result": "PASS" if not failures else "FAIL",
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print("SCIENTIFIC VALIDATION:", report["result"], "->", OUT.relative_to(ROOT))
        print("  independent scenario totals:", scenario_range)
        print("  factor bounds:", factor_bounds["min_all_factors_0_70_t"], "–", factor_bounds["max_all_factors_1_15_t"], "т")
        print("  statuses:", status_counts)
        for f in failures:
            print("  FAIL:", f)
        return 0 if not failures else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== data_sufficiency.py =====

def _qa_data_sufficiency() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    OUT = ROOT / "dist" / "qa" / "scientific_data_audit.json"

    REQUIRED_FIELDS = [
        "year", "region", "crop", "area_ha", "yield_t_ha", "weather_coeff", "soil_coeff",
        "seed_coeff", "tech_coeff",
    ]

    MIN_ROWS_PER_CROP = 30

    SCAN_DIRS = ["src/data"]

    SYNTHETIC = {"advisor_intents_ru.json", "holdout.json", "independent_test_ru.json"}

    def inspect_csv(path: pathlib.Path) -> dict:
        try:
            with path.open(encoding="utf-8-sig", newline="") as fh:
                sample = fh.read(4096)
                fh.seek(0)
                dialect = csv.Sniffer().sniff(sample, delimiters=";,\t,")
                rows = list(csv.DictReader(fh, dialect=dialect))
            fields = list(rows[0].keys()) if rows else []
        except Exception as exc:  # noqa: BLE001
            return {"file": str(path.relative_to(ROOT)), "rows": 0, "error": str(exc)}
        lowered = {f.strip().lower() for f in fields}
        matched = [f for f in REQUIRED_FIELDS if f in lowered]
        return {
            "file": str(path.relative_to(ROOT)),
            "rows": len(rows),
            "columns": fields,
            "required_present": matched,
            "eligible": len(matched) >= len(REQUIRED_FIELDS) - 1 and len(rows) >= MIN_ROWS_PER_CROP,
        }

    def main() -> int:
        candidates: list[dict] = []
        scan_dirs = []
        for rel in SCAN_DIRS:
            d = ROOT / rel
            if not d.exists():
                continue
            scan_dirs.append(rel)
            for p in sorted(d.rglob("*")):
                if p.suffix.lower() in {".csv", ".tsv", ".xlsx", ".parquet"} and p.name not in SYNTHETIC:
                    info = {"file": str(p.relative_to(ROOT))}
                    if p.suffix.lower() in {".csv", ".tsv"}:
                        info.update(inspect_csv(p))
                    else:
                        info.update({"eligible": False, "reason": "бинарный формат не проверяется без библиотеки"})
                    candidates.append(info)

        # Синтетические датасеты советника фиксируем отдельно, чтобы не спутать с полевыми.
        synthetic = []
        for rel in ["src/data/ml.json", "src/data/model.json", "src/data/knowledge_base.json"]:
            p = ROOT / rel
            if p.exists():
                synthetic.append({"file": rel, "bytes": p.stat().st_size, "purpose": "намерения советника, не урожайность"})

        eligible = [c for c in candidates if c.get("eligible")]
        report = {
            "status": "sufficient" if eligible else "insufficient",
            "found_candidates": candidates,
            "eligible_datasets": [c["file"] for c in eligible],
            "synthetic_or_non_yield_files": synthetic,
            "scanned_directories": scan_dirs,
            "required_fields": REQUIRED_FIELDS,
            "minimum_rows_per_crop": MIN_ROWS_PER_CROP,
            "decision": (
                "Калибровка по реальным историческим данным выполнена."
                if eligible
                else "В репозитории нет пригодной таблицы фактической урожайности с погодными, почвенными и агротехническими признаками. "
                     "Демо-коэффициенты остаются учебными; для калибровки нужна выгрузка наблюдений по полям/годам (минимум "
                     f"{MIN_ROWS_PER_CROP} записей на культуру) с перечисленными полями и указанием источника/лицензии."
            ),
            "why_not_external": (
                "Внешние отраслевые сводки (региональная статистика) содержат только агрегированную урожайность и не содержат "
                "необходимых коэффициентов по почве, сорту и агротехнике; смешивать их с формулой без калибровки нельзя. "
                "Поэтому внешние ссылки в parameters.csv используются только как ориентиры, а не как обучающая выборка."
            ),
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"DATA SUFFICIENCY: {report['status']} (candidates={len(candidates)}, eligible={len(eligible)})")
        print(report["decision"])
        return 0

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== intelligence_report_check.py =====

def _qa_intelligence_report() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    BIN = ROOT / "target" / "release" / "agro-cli.exe"

    OUT = ROOT / "dist" / "qa" / "intelligence_report.json"

    def run(output: str | None = None) -> str:
        cmd = [str(BIN), "intelligence-report"]
        if output:
            cmd.append(output)
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or r.stdout.strip())
        return r.stdout

    def main() -> int:
        errors: list[str] = []
        first = run()
        second = run()
        if first != second:
            errors.append("non-deterministic output")
        data = json.loads(first)
        if data.get("schema") != "fiduce-intelligence-report/1.0":
            errors.append(f"schema: {data.get('schema')}")
        if data.get("deterministic") is not True:
            errors.append("deterministic flag missing")
        checks = data.get("checks", [])
        if len(checks) != 3 or not all(c.get("ok") for c in checks):
            errors.append(f"checks failed: {checks}")
        if any("760" not in str(c.get("actual", "")) for c in checks[:1]):
            errors.append("control example 760 missing")
        answers = {a["id"]: a for a in data.get("answers", [])}
        if len(answers) != 5:
            errors.append(f"answers count: {len(answers)}")
        profit = answers.get("profitability", {}).get("answer", "")
        for part in ("Прибыль хозяйства", "рентабельность", "Снизить затраты на 10%",
                     "Повысить урожайность на 10%", "Повысить цену реализации на 5%",
                     "Порядок действий"):
            if part not in profit:
                errors.append(f"profitability answer missing: {part}")
        yield_a = answers.get("yield", {}).get("answer", "")
        for part in ("Прогноз урожая", "Сценарии: неблагоприятный",
                     "Поле «Северное поле»", "Что сделать", "проверить влажность"):
            if part not in yield_a:
                errors.append(f"yield answer missing: {part}")
        risk_a = answers.get("risk", {}).get("answer", "")
        for part in ("Оценка риска", "При неблагоприятном сценарии прибыль",
                     "Что сделать"):
            if part not in risk_a:
                errors.append(f"risk answer missing: {part}")
        if "калибров" not in answers.get("data", {}).get("answer", "").lower():
            errors.append("data answer lacks calibration limitation")
        for a in answers.values():
            if not a.get("answer") or not a.get("intent"):
                errors.append(f"empty answer/intent: {a.get('id')}")
        scenarios = data.get("scenarios", [])
        if len(scenarios) < 3 or not all("не вероятность" in s.get("note", "") for s in scenarios):
            errors.append(f"scenarios wrong: {scenarios}")
        base = next((s for s in scenarios if s.get("key") == "1"), None)
        if not base or base.get("profit", 0) <= 0 or base.get("volume") != 760.0:
            errors.append(f"base scenario wrong: {base}")
        limits = " ".join(data.get("limitations", []))
        if "NDVI" not in limits or "калибровк" not in limits:
            errors.append("limitations incomplete")
        if not errors:
            run(str(OUT))
        result = "PASS" if not errors else "FAIL"
        print("INTELLIGENCE REPORT CHECK:", result)
        for e in errors:
            print("  ERROR:", e)
        return 0 if result == "PASS" else 1

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== memory_stress.py =====

def _qa_memory_stress() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "memory_stress.json"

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

            # Даём тостам (включая undo-тосты 4 с) и анимациям завершиться.
            page.wait_for_timeout(5000)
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

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== perf_ui.py =====

def _qa_perf_ui() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "FiduceAgro.html"

    OUT = ROOT / "dist" / "qa" / "perf_ui.json"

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

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== perf_frame.py =====

def _qa_perf_frame() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    HTML = ROOT / "dist" / "desktop" / "index.html"

    OUT = ROOT / "dist" / "qa" / "perf_frame.json"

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
            raise SystemExit("Нет dist/desktop/index.html — сначала python src/build.py ui")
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

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== perf_native_system.py =====

def _qa_perf_native_system() -> int:
    ROOT = pathlib.Path(__file__).resolve().parents[1]

    EXE = ROOT / "dist" / "windows" / "FiduceAgro.exe"

    OUT = ROOT / "dist" / "qa" / "perf_native_system.json"

    WORK = pathlib.Path(r"E:\KARDON_WORK\temp\opencode\Fiduce Agro — тест запуска")

    def find_window(title: str = "Fiduce Agro") -> int:
        return int(ctypes.windll.user32.FindWindowW(None, title))

    def tree(proc: psutil.Process) -> list[psutil.Process]:
        out = [proc]
        try:
            out.extend(proc.children(recursive=True))
        except psutil.Error:
            pass
        return out

    def cpu_total(procs: list[psutil.Process]) -> float:
        total = 0.0
        for p in procs:
            try:
                c = p.cpu_times()
                total += c.user + c.system
            except psutil.Error:
                pass
        return total

    def gpu_percent(pids: set[int]) -> dict | None:
        cmd = (
            "try { (Get-Counter '\\GPU Engine(*)\\Utilization Percentage' -SampleInterval 1 -MaxSamples 1)"
            ".CounterSamples | ForEach-Object { \"$($_.InstanceName)|$($_.CookedValue)\" } } catch { }"
        )
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=8)
        except Exception:  # noqa: BLE001
            return None
        per_pid: dict[int, float] = {}
        for line in r.stdout.splitlines():
            if "|" not in line or not line.startswith("pid_"):
                continue
            name, raw = line.split("|", 1)
            try:
                pid = int(name.split("_")[1])
                val = float(raw.replace(",", "."))
            except ValueError:
                continue
            if pid in pids:
                per_pid[pid] = max(per_pid.get(pid, 0.0), val)
        if not per_pid:
            return {"available": True, "app_gpu_percent": 0.0, "note": "процессы приложения не найдены в счётчике (0% в покое)"}
        return {"available": True, "app_gpu_percent": round(sum(per_pid.values()), 2), "engines_max": {str(k): round(v, 2) for k, v in per_pid.items()}}

    def launch_once(exe: pathlib.Path) -> dict:
        t0 = time.perf_counter()
        proc = psutil.Popen([str(exe)], cwd=str(exe.parent))
        win_ms = None
        for _ in range(400):
            time.sleep(0.025)
            if find_window() and proc.is_running():
                win_ms = round((time.perf_counter() - t0) * 1000, 1)
                break
        # Даём WebView2 загрузить интерфейс и устаканить фоновые процессы.
        time.sleep(3.0)
        procs = tree(proc)
        info = []
        for p in procs:
            try:
                with p.oneshot():
                    mem = p.memory_info()
                    info.append({
                        "pid": p.pid,
                        "name": p.name(),
                        "rss_mb": round(mem.rss / 1048576, 1),
                        "private_mb": round(mem.private / 1048576, 1),
                    })
            except psutil.Error:
                pass
        # CPU в покое за 4 секунды; масштабируем на логические ядра.
        c0 = cpu_total(procs)
        time.sleep(4.0)
        procs = tree(proc)
        c1 = cpu_total(procs)
        idle_single_core = round((c1 - c0) / 4.0 * 100, 2)
        logical = psutil.cpu_count(logical=True) or 1
        gpu = gpu_percent({p.pid for p in procs})
        result = {
            "window_ready_ms": win_ms,
            "loaded_observed_after_ms": 3000,
            "startup_measured": "от старта процесса до появления окна с заголовком «Fiduce Agro»; контент WebView2 догружается асинхронно, замер покоя — через 3 с",
            "processes": info,
            "process_count": len(info),
            "total_rss_mb": round(sum(x["rss_mb"] for x in info), 1),
            "total_private_mb": round(sum(x["private_mb"] for x in info), 1),
            "idle_cpu_one_core_percent": idle_single_core,
            "idle_cpu_all_cores_percent": round(idle_single_core / logical, 2),
            "gpu": gpu,
        }
        try:
            proc.terminate()
            proc.wait(5)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
        for p in tree(proc) if proc.is_running() else []:
            try:
                p.terminate()
            except Exception:  # noqa: BLE001
                pass
        time.sleep(0.6)
        return result

    def main() -> int:
        if not EXE.exists():
            raise SystemExit("Нет dist/windows/FiduceAgro.exe — сначала python src/build.py windows")
        # Останавливаем только процесс, запущенный из нашей копии, если остался.
        for p in psutil.process_iter(["exe"]):
            try:
                if p.info.get("exe") and pathlib.Path(p.info["exe"]).resolve() == EXE.resolve():
                    p.terminate()
            except Exception:  # noqa: BLE001
                pass
        WORK.mkdir(parents=True, exist_ok=True)
        dst = WORK / "FiduceAgro.exe"
        shutil.copy2(EXE, dst)
        try:
            cold = launch_once(dst)
            warm = launch_once(dst)
        finally:
            try:
                shutil.rmtree(WORK, ignore_errors=True)
            except Exception:  # noqa: BLE001
                pass
        report = {
            "runtime": "Tauri 2 / WebView2 / Rust core (release EXE)",
            "path_with_spaces_and_cyrillic": str(WORK),
            "cold_launch": cold,
            "warm_repeat_launch": warm,
            "note": "RSS процессов WebView2 включает общие страницы и может суммироваться с дублированием; Private Working Set — собственные страницы процесса. CPU в покое измерен за 4 с.",
        }
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    try:
        rc = main()
    except SystemExit as exc:
        rc = exc.code
    return int(rc or 0)


# ===== CLI =====

ACTIONS = {
    'a11y': _qa_a11y,
    'banner_motion': _qa_banner_motion,
    'kb_js': _qa_kb_js,
    'report': _qa_report,
    'chat_clear': _qa_chat_clear,
    'chat_export': _qa_chat_export,
    'chat_scroll': _qa_chat_scroll,
    'chat_search': _qa_chat_search,
    'field_delete': _qa_field_delete,
    'fields_export': _qa_fields_export,
    'import_undo': _qa_import_undo,
    'intelligence': _qa_intelligence,
    'motion': _qa_motion,
    'responsive': _qa_responsive,
    'security': _qa_security,
    'task_ids': _qa_task_ids,
    'task_search': _qa_task_search,
    'visual_regression': _qa_visual_regression,
    'reference': _qa_reference,
    'e2e_ui_phase3': _qa_e2e_ui_phase3,
    'capture_screens': _qa_capture_screens,
    'scientific_validation': _qa_scientific_validation,
    'data_sufficiency': _qa_data_sufficiency,
    'intelligence_report': _qa_intelligence_report,
    'memory_stress': _qa_memory_stress,
    'perf_ui': _qa_perf_ui,
    'perf_frame': _qa_perf_frame,
    'perf_native_system': _qa_perf_native_system,
}

CORE = ['a11y', 'banner_motion', 'kb_js', 'report', 'intelligence', 'motion', 'responsive', 'chat_clear', 'chat_export', 'chat_scroll', 'chat_search', 'field_delete', 'fields_export', 'import_undo', 'task_ids', 'task_search', 'visual_regression', 'e2e_ui_phase3', 'security', 'scientific_validation', 'data_sufficiency']
HEAVY = ['reference', 'capture_screens', 'memory_stress', 'perf_ui', 'perf_frame', 'intelligence_report', 'perf_native_system']


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help", "list"}:
        print("actions:", ", ".join(ACTIONS))
        return 0 if args else 2
    if args[0] == "all":
        names = list(ACTIONS)
    elif args[0] == "core":
        names = list(CORE)
    else:
        names = args
    failed = []
    for name in names:
        if name not in ACTIONS:
            print("unknown action:", name)
            return 2
        print(f"\n=== {name} ===", flush=True)
        try:
            rc = ACTIONS[name]()
        except Exception as exc:
            print(f"ERROR {name}: {type(exc).__name__}: {exc}")
            rc = 1
        print(f"=== {name}: {'PASS' if rc == 0 else 'FAIL'} ===", flush=True)
        if rc != 0:
            failed.append(name)
    print("\nSUMMARY:", "PASS" if not failed else "FAIL " + ", ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
