"""Проверка поиска по задачам (офлайн HTML, file://).

Сценарий: две задачи (активная «Проверить влажность поля 2», выполненная
«Купить семена подсолнечника»), экран «Задачи»:
- ввод «влажн» скрывает выполненную задачу, оставляет активную, счётчик
  «Найдено: 1 из 2», фокус остаётся в поле поиска (DOM не перерисовывается),
  появляется кнопка «Очистить поиск»;
- кнопка «Очистить поиск» возвращает обе задачи, пустой счётчик, фокус в поле
  и скрывает себя;
- запрос без совпадений показывает «Нет задач по запросу» и «Найдено: 0 из 2»;
- фильтр «Выполненные (1)» + поиск «купить» → 1 из 1;
- фильтр «Выполненные (1)» + поиск «влажн» → 0 из 1, пустое состояние;
- очистка поиска возвращает выполненную задачу; «Все (2)» → обе;
- запрос сохраняется в sessionStorage `fiduce-task-query`, после перезагрузки
  поле и фильтрация восстанавливаются с тем же счётчиком; кнопка «Очистить
  поиск» очищает поле, счётчик и ключ sessionStorage.

Отчёт: docs/reports/task_search.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "task_search.json"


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


if __name__ == "__main__":
    sys.exit(main())
