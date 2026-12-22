"""Проверка фирменного баннера и правил остановки motion-движка.

Сценарии:
1. Запуск: баннер получает класс m-hero-intro и мягко проявляется, затем
   класс снимается; три SVG-волны hero-waves непрерывно дрейфуют
   (hw-drift-1/2/3) даже в покое — фирменное живое полотно без фото.
2. Наведение на кнопку «Запустить расчёт»: временный GPU-слой m-hero-live,
   небольшой сдвиг/масштаб; после ухода возврат к статическому состоянию.
3. Прокрутка: едва заметное смещение фонового слоя, затем возврат и снятие слоя.
4. CTA: переход на «Поля» сразу (без ожидания анимации) с классом m-page-fwd.
5. Reduced motion: классы движения не добавляются, анимаций 0.
6. Скрытая вкладка: visibilitychange снимает motion-классы.
7. Liquid glass fallback: при prefers-reduced-transparency размытие отключено.

Отчёт: docs/reports/banner_motion.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "banner_motion.json"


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
        # 1–4. Обычный режим, десктоп с мышью.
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
        idle = page.evaluate("""() => {
          const h = document.querySelector('.hero');
          const waves = [...document.querySelectorAll('.hero-waves path')];
          return {cls: h && h.className,
                  running: document.getAnimations().filter(a => a.playState === 'running').length,
                  waveCount: waves.length,
                  waveAnims: waves.map(p => getComputedStyle(p).animationName),
                  transform: getComputedStyle(h, '::after').transform};
        }""")
        check("intro_finishes_waves_always_run",
              "m-hero-intro" not in (idle["cls"] or "") and idle["running"] >= 3
              and idle["waveCount"] == 3 and idle["waveAnims"] == ["hw-drift-1", "hw-drift-2", "hw-drift-3"]
              and idle["transform"] in ("none", "matrix(1, 0, 0, 1, 0, 0)"), idle)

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
        page.mouse.move(5, 500)
        page.wait_for_timeout(360)
        left = page.evaluate("""() => {
          const h = document.querySelector('.hero');
          return {cls: h.className, hx: h.style.getPropertyValue('--hx'),
                  hs: h.style.getPropertyValue('--hs')};
        }""")
        check("pointer_leave_returns_static",
              "m-hero-live" not in left["cls"] and left["hx"] == "0px" and left["hs"] == "1", left)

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
        rest = page.evaluate("""() => {
          const h = document.querySelector('.hero');
          return {cls: h.className, hy: h.style.getPropertyValue('--hy'),
                  running: document.getAnimations().filter(a => a.playState === 'running').length};
        }""")
        check("scroll_parallax_settles_waves_run",
              "m-hero-live" not in rest["cls"] and rest["hy"] == "0px" and rest["running"] >= 3, rest)

        page.locator(".hero button").first.click()
        page.wait_for_timeout(40)
        cta = page.evaluate("""() => ({page, cls: document.getElementById('screen').className,
                                 heading: document.querySelector('#screen .heading h1')?.textContent})""")
        check("cta_immediate_linked_transition",
              cta["page"] == "fields" and "m-page-fwd" in cta["cls"]
              and "Поля" in (cta["heading"] or ""), cta)

        # 6. Скрытая вкладка снимает motion-классы.
        page.evaluate("window.scrollTo(0,0); go('home'); window.scrollTo(0, 3)")
        page.wait_for_timeout(80)
        hidden = page.evaluate("""() => {
          Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
          document.dispatchEvent(new Event('visibilitychange'));
          const h = document.querySelector('.hero');
          const r = {cls: h.className, hy: h.style.getPropertyValue('--hy'),
                     allowed: motionAllowed()};
          delete document.hidden;
          document.dispatchEvent(new Event('visibilitychange'));
          return r;
        }""")
        check("hidden_pauses_banner",
              "m-hero-live" not in hidden["cls"] and "m-hero-intro" not in hidden["cls"]
              and hidden["allowed"] is False, hidden)
        report["js_errors_desktop"] = js_errors
        check("desktop_js_errors", not js_errors, js_errors)
        ctx.close()

        # 5. Reduced motion.
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
        page = ctx.new_page()
        page.set_content(html)
        page.wait_for_timeout(120)
        red = page.evaluate("""() => {
          go('home');
          const h = document.querySelector('.hero');
          const b = h.querySelector('button'); b.dispatchEvent(new PointerEvent('pointerenter'));
          return {cls: h.className, anim: getComputedStyle(h, '::after').animationName,
                  running: document.getAnimations().length, allowed: motionAllowed()};
        }""")
        check("reduced_motion_no_banner_motion",
              red["allowed"] is False and "m-hero" not in red["cls"].replace("hero", "")
              and red["anim"] == "none" and red["running"] == 0, red)
        ctx.close()

        # 7. Reduced transparency: blur отключён у нижней навигации.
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


if __name__ == "__main__":
    sys.exit(main())
