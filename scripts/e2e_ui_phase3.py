"""Функциональный E2E интерфейса Fiduce Agro Phase 3 (Chromium/Playwright).

Проверяет браузерную сборку `dist/desktop/index.html` (JS-резерв) без сети:
1. демо-режим: маршрут, три контрольные проверки, отсутствие JS-ошибок;
2. паритет токенизатора Rust/JS по эталонному набору;
3. undo/redo (кнопки и Ctrl+Z / Ctrl+Y) на задачах и полях;
4. валидацию коэффициентов без порчи состояния;
5. модальные окна: role=dialog, автофокус, Escape, возврат фокуса;
6. отсутствие горизонтального переполнения на 390×844 для новых экранов.

Запуск: python scripts/build_desktop_ui.py && python scripts/e2e_ui_phase3.py
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML_PATH = ROOT / "dist" / "desktop" / "index.html"
PARITY = ROOT / "ml" / "evaluation" / "tokenizer_parity.json"
REPORT = ROOT / "docs" / "reports" / "ui_e2e.json"


def main() -> int:
    if not HTML_PATH.exists():
        raise SystemExit("Нет dist/desktop/index.html — сначала python scripts/build_desktop_ui.py")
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
        parity = json.loads(PARITY.read_text(encoding="utf-8"))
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


if __name__ == "__main__":
    sys.exit(main())
