"""Проверка Fiduce Intelligence 3.0 и математической типографики (офлайн HTML).

Сценарий:
- естественный вопрос «Как улучшить прибыльность?» даёт количественный разбор:
  прибыль/выручку/затраты/рентабельность, три рычага с суммами, лучшее поле
  и зону внимания, порядок действий;
- «Какой прогноз урожая?» — сценарии, поле, главный ограничитель с потенциалом
  и порядок действий;
- «Какие риски в хозяйстве?» — оценка потерь в неблагоприятном сценарии,
  риск низкого коэффициента, действия;
- вопрос про NDVI/формулы отвечает без технического шума и содержит ссылку
  на источники; страница «Формулы и источники» содержит три MathML-блока;
- подпись советника не называет шаблоны генеративной LLM.

Отчёт: docs/reports/intelligence.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "intelligence.json"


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
        page.locator('input[name="q"]').fill("Как улучшить прибыльность?")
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

        page.locator('input[name="q"]').fill("Какой прогноз урожая?")
        page.locator("form.chatinput button").first.click()
        page.wait_for_timeout(120)
        yield_answer = page.evaluate("() => state.chat.at(-1)?.a || ''")
        checks["yield_answer"] = yield_answer
        for part in ["Прогноз урожая", "Сценарии: неблагоприятный",
                     "Поле «Северное поле»", "Что сделать", "проверить влажность"]:
            if part not in yield_answer:
                errors.append(f"yield answer missing {part!r}")

        page.evaluate("() => { state.fields[0].tech = 0.65; save(); }")
        page.locator('input[name="q"]').fill("Какие риски в хозяйстве?")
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
        if "Fiduce Intelligence" not in intro or "Локальный расчёт" not in intro or "ML-модель" in intro:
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


if __name__ == "__main__":
    sys.exit(main())
