"""Проверка motion-движка Fiduce Agro в Chromium (Playwright).

Что проверяется:
1. Обычный режим: на каждой странице при входе запускаются анимации появления
   (mRise/mFade/mPop), счётчики метрик анимируются, через 800 мс все анимации
   завершены и интерфейс находится в конечном состоянии (opacity=1, transform=none).
2. Модальное окно и тост получают mPop/mToast.
3. prefers-reduced-motion: reduce: анимации и переходы полностью отключены,
   контент сразу виден (конечное состояние совпадает с эталоном дизайна).
4. Во время переходов нет JS-ошибок, исключений и горизонтального переполнения.

Отчёт: docs/reports/motion_report.json. Код возврата 1 при нарушении.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "motion_report.json"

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


if __name__ == "__main__":
    sys.exit(main())
