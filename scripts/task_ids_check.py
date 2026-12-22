"""Проверка уникальности ID задач при быстром добавлении (офлайн HTML, file://).

Регрессия: id=Date.now() давал одинаковые id двум задачам, добавленным в одну
миллисекунду (например, двойной вызов askForm/быстрый ввод), после чего
удаление/переключение одной задачи затрагивало обе.

Сценарий: заморозить Date.now() константой, добавить 3 задачи, проверить:
- все id различны и строго возрастают;
- deleteTask(id второй) удаляет ровно одну задачу;
- toggleTask(id третьей) переключает ровно одну;
- текст обрезается до 300 символов; пустой текст не добавляется;
- бейдж активных задач в меню не показывается при 0, имеет aria-hidden=true,
  а кнопка меню и обе кнопки-колокольчика получают aria-label
  «Задачи: активных N»;
- поле новой задачи имеет maxlength=300 и aria-describedby=taskLen, счётчик
  «Символов: N / 300» и « · достигнут лимит» на 300, очищается при пустом поле;
- на экране «Задачи» сводка скрыта при пустом списке и показывает
  «Всего задач: N · выполнено: X · осталось: Y» после добавления/отметки;
- фильтр задач «Все / Активные / Выполненные» с aria-pressed: активные
  показывает только невыполненные, выполненные — только отмеченные,
  «Все» — обе; панель фильтра скрыта при пустом списке;
- удаление одной задачи: кнопка строки открывает модалку «Удалить задачу?»
  с текстом задачи, «Отмена» сохраняет список, подтверждение удаляет
  и показывает toast «Задача удалена» с кнопкой «Отменить», возвращающей
  задачу; undo также возвращает задачу;
- «Очистить выполненные»: кнопка есть только при наличии отмеченных,
  подтверждение через модалку, удаление выполненных, undo возвращает их;
- выбранный фильтр сохраняется в localStorage `fiduce-task-filter` и
  восстанавливается после перезагрузки; неизвестное значение сбрасывается на «Все»;
- доступные имена чекбоксов и кнопок удаления включают действие и текст задачи
  (обрезка до 80 символов + «…»), различаются для выполненных и активных.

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


if __name__ == "__main__":
    sys.exit(main())
