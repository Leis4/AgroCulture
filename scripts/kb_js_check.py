"""Проверка локальной базы знаний в JS-резерве (офлайн HTML без Tauri-моста).

Сценарии:
1. Вопрос «Что показывает NDVI?» → ответ содержит тему, «Источник:»,
   «Обновлено:», «Ограничения:»; в чат добавлена пара сообщений.
2. Вопрос «Какая кислотность почвы оптимальна?» → статья о pH.
3. Числовой вопрос о поле «Сколько прибыли у первого поля?» не перехватывается
   БЗ (в ответе нет «Источник:», это обычный ответ резерва).
4. Явная задача «Запиши задачу: проверить NDVI на поле 1» добавляет задачу,
   а не отвечает статьёй БЗ.
5. Число статей в HTML совпадает с knowledge/knowledge_base.json.

Отчёт: docs/reports/kb_js.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "kb_js.json"


def main() -> int:
    html = HTML.read_text(encoding="utf-8")
    kb = json.loads((ROOT / "knowledge" / "knowledge_base.json").read_text(encoding="utf-8"))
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


if __name__ == "__main__":
    sys.exit(main())
