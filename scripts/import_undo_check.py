"""Проверка импорта резервной копии и его отмены (JS-резерв, офлайн HTML).

Сценарии:
1. Импорт валидной копии (другое имя/регион, одно поле, задача и чат) заменяет
   состояние, сохраняет его в localStorage, закрывает модалку и кладёт прежнее
   состояние в историю отмены.
2. undo() возвращает прежние данные (имя, число полей), redo() — импортированные.
3. Невалидный JSON и невалидная форма чата (элемент-строка) отклоняются:
   состояние не меняется, toast «Неверный формат резервной копии», лишней
   записи в undoStack нет.
4. Копия больше 1 МБ отклоняется до разбора: состояние и история не меняются,
   toast «Резервная копия больше 1 МБ». Лимит считается в байтах UTF-8:
   строка из кириллицы с raw.length < 1 МБ, но UTF-8 > 1 МБ отклоняется.
5. Копия ровно 1 МиБ (1 048 576 байт UTF-8) принимается.
6. Диалог импорта сообщает, что действие можно отменить, и лимит 1 МБ.
7. Живой счётчик под textarea показывает байты UTF-8 из 1 048 576, при
   превышении добавляет «превышен лимит 1 МБ», класс overlimit и блокирует
   кнопку «Импортировать»; при очистке поля текст сбрасывается, кнопка снова
   активна.

Отчёт: docs/reports/import_undo.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "import_undo.json"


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


if __name__ == "__main__":
    sys.exit(main())
