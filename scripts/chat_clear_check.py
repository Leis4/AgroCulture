"""Проверка очистки истории чата советника (JS-резерв, офлайн HTML).

Сценарии:
1. После двух вопросов в state.chat 2 пары сообщений, на экране «Советник»
   появляется кнопка «Очистить историю (2)».
2. Открытие подтверждения → «Отмена» сохраняет историю.
3. Подтверждение «Очистить» → state.chat=[], модалка закрыта, toast показан,
   в DOM остаётся только приветственное сообщение.
4. Ctrl+Z (undo) возвращает историю (2 сообщения) и кнопку очистки.
5. Пустой чат: кнопка очистки не отображается.

Отчёт: docs/reports/chat_clear.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "chat_clear.json"


def main() -> int:
    html = HTML.read_text(encoding="utf-8")
    errors: list[str] = []
    checks: dict[str, object] = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
        errs: list[str] = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(HTML.resolve().as_uri())
        page.wait_for_timeout(150)
        page.evaluate("""async () => {
          go('assistant');
          await askForm({preventDefault(){}, target:{q:{value:'Что показывает NDVI?'}}});
          await askForm({preventDefault(){}, target:{q:{value:'Какая кислотность почвы оптимальна?'}}});
        }""")
        page.wait_for_timeout(80)
        state1 = page.evaluate("""() => ({
          chat: state.chat.length,
          button: [...document.querySelectorAll('#screen button')].some(b => b.textContent.includes('Очистить историю (2)')),
          userMsgs: document.querySelectorAll('#chatlog .message.user').length
        })""")
        checks["after_two_questions"] = state1
        if state1 != {"chat": 2, "button": True, "userMsgs": 2}:
            errors.append(f"unexpected state after questions: {state1}")

        page.locator("#screen button", has_text="Очистить историю").click()
        page.wait_for_timeout(60)
        page.locator("#dialog button", has_text="Отмена").click()
        page.wait_for_timeout(60)
        cancel = page.evaluate("() => ({chat: state.chat.length, dialog: document.querySelectorAll('#dialog .overlay').length})")
        checks["cancel_keeps_history"] = cancel
        if cancel["chat"] != 2:
            errors.append(f"cancel lost history: {cancel}")

        page.locator("#screen button", has_text="Очистить историю").click()
        page.wait_for_timeout(60)
        page.locator("#dialog button", has_text="Очистить").click()
        page.wait_for_timeout(80)
        cleared = page.evaluate("""() => ({
          chat: state.chat.length,
          dialog: document.querySelectorAll('#dialog .overlay').length,
          messages: document.querySelectorAll('#chatlog .message').length,
          button: [...document.querySelectorAll('#screen button')].some(b => b.textContent.includes('Очистить историю')),
          toast: (document.querySelector('.toast')?.textContent || '')
        })""")
        checks["confirm_clears"] = cleared
        if cleared["chat"] != 0 or cleared["messages"] != 1 or cleared["button"] or cleared["dialog"] != 0:
            errors.append(f"clear failed: {cleared}")
        if "очищена" not in cleared["toast"].lower():
            errors.append(f"clear toast missing: {cleared['toast']}")

        page.evaluate("() => undo()")
        page.wait_for_timeout(80)
        undone = page.evaluate("""() => ({chat: state.chat.length,
          button: [...document.querySelectorAll('#screen button')].some(b => b.textContent.includes('Очистить историю (2)'))})""")
        checks["undo_restores"] = undone
        if undone["chat"] != 2 or not undone["button"]:
            errors.append(f"undo did not restore chat: {undone}")

        checks["js_errors"] = errs
        errors.extend(f"js: {e}" for e in errs)
        browser.close()
    result = "PASS" if not errors else "FAIL"
    OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("CHAT CLEAR CHECK:", result)
    for k, v in checks.items():
        print(" ", k, "=>", str(v)[:140])
    for e in errors:
        print("  ERROR:", e)
    return 0 if result == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
