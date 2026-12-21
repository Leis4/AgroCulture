"""Проверка уникальности ID задач при быстром добавлении (офлайн HTML, file://).

Регрессия: id=Date.now() давал одинаковые id двум задачам, добавленным в одну
миллисекунду (например, двойной вызов askForm/быстрый ввод), после чего
удаление/переключение одной задачи затрагивало обе.

Сценарий: заморозить Date.now() константой, добавить 3 задачи, проверить:
- все id различны и строго возрастают;
- deleteTask(id второй) удаляет ровно одну задачу;
- toggleTask(id третьей) переключает ровно одну;
- текст обрезается до 300 символов; пустой текст не добавляется;
- на экране «Задачи» сводка скрыта при пустом списке и показывает
  «Всего задач: N · выполнено: X · осталось: Y» после добавления/отметки.

Отчёт: docs/reports/task_ids.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "task_ids.json"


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
          go('tasks');
          const emptySummary = !!document.getElementById('tasksSummary');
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
          const summary = document.getElementById('tasksSummary')?.textContent || '';
          return {empty, addedA, ids, unique, increasing, afterDelete, done, summary, emptySummary,
                  lenC: state.tasks.find(t => t.id === idC)?.text.length || 0};
        }""")
        checks = res
        ok = (res["empty"] is False and res["unique"] and res["increasing"]
              and len(res["afterDelete"]) == 2 and res["afterDelete"][0] == "Задача A"
              and res["afterDelete"][1].startswith("XXXXXXXXXXXX")
              and len(res["done"]) == 2 and res["done"][0]["done"] is False
              and res["done"][1]["done"] is True and res["lenC"] == 300
              and res["emptySummary"] is False
              and res["summary"] == "Всего задач: 2 · выполнено: 1 · осталось: 1")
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


if __name__ == "__main__":
    sys.exit(main())
