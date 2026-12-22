"""Проверка фирменного баннера: фирменное фото + постоянно движущиеся контуры полей.

Сценарии:
1. Запуск: баннер мягко проявляется (m-hero-intro), затем класс снимается;
   фирменное изображение поля сохранено в ::after; в баннере ровно 5 контурных
   линий без заливки и без градиентов.
2. В покое, без действий пользователя, атрибут d каждой линии меняется
   (плавная деформация геометрии), соседние линии имеют разные фазы,
   а циклы лежат в диапазоне 8–16 с.
3. Курсор/касание меняют фазу и амплитуду волн (чистая функция heroContourPath),
   наведение на кнопку и уход возвращают статическое положение фото.
4. Прокрутка даёт лёгкий параллакс фото; волны при этом продолжают двигаться.
5. CTA сразу переходит на «Поля».
6. Вне экрана (IntersectionObserver) и в скрытой вкладке рендеринг волн
   останавливается; после возврата возобновляется.
7. Reduced motion: контуры статичны, анимаций нет.
8. Живой фон можно отключить в настройках (чекбокс «Живой фон баннера»).
9. Liquid glass fallback: при prefers-reduced-transparency размытие отключено.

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


if __name__ == "__main__":
    sys.exit(main())
