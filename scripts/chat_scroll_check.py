"""Проверка кнопки «К последнему сообщению» в советнике (офлайн HTML, file://).

Сценарий: пустой чат → кнопки нет. Добавляем 12 сообщений (искусственно
ограничиваем высоту #chatlog до 70px), прокручиваем вверх, нажимаем кнопку:
- scrollTop доходит до низа (scrollTop + clientHeight >= scrollHeight - 2);
- последнее сообщение видно в пределах контейнера;
- после поиска, скрывающего часть пар, кнопка прокручивает к последнему
  видимому сообщению;
- при reduced-motion прокрутка мгновенная (без зависимости от rAF).

Отчёт: docs/reports/chat_scroll.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "chat_scroll.json"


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
        empty_btn = page.evaluate("""() => {
          state.chat = []; go('assistant');
          return [...document.querySelectorAll('#screen button')].some(b => b.textContent.includes('К последнему сообщению'));
        }""")
        checks["absent_when_empty"] = not empty_btn
        if empty_btn:
            errors.append("scroll-to-end visible with empty chat")
        res = page.evaluate("""async () => {
          state.chat = Array.from({length: 12}, (_, i) => ({q: 'Вопрос номер ' + (i + 1), a: 'Ответ номер ' + (i + 1)}));
          go('assistant');
          await new Promise(r => setTimeout(r, 60));
          const c = document.getElementById('chatlog');
          c.style.maxHeight = '70px';
          c.scrollTop = 0;
          await new Promise(r => setTimeout(r, 30));
          const btn = [...document.querySelectorAll('#screen button')].find(b => b.textContent.includes('К последнему сообщению'));
          const before = {top: c.scrollTop, sh: c.scrollHeight, ch: c.clientHeight};
          btn.click();
          await new Promise(r => setTimeout(r, 120));
          const after = {top: c.scrollTop, sh: c.scrollHeight, ch: c.clientHeight};
          const last = [...c.querySelectorAll('.chatpair .message')].pop();
          const cr = c.getBoundingClientRect(), lr = last.getBoundingClientRect();
          const lastVisible = lr.bottom <= cr.bottom + 2 && lr.top >= cr.top - 2;
          // Фильтр скрывает все пары, кроме первой; кнопка должна прокрутить к ней.
          const input = document.getElementById('chatSearch');
          input.value = 'номер 1'; input.dispatchEvent(new Event('input'));
          await new Promise(r => setTimeout(r, 40));
          c.scrollTop = 0;
          btn.click();
          await new Promise(r => setTimeout(r, 120));
          const vis = [...c.querySelectorAll('.chatpair:not([hidden])')];
          const lastVis = vis[vis.length - 1].querySelectorAll('.message');
          const lv = lastVis[lastVis.length - 1].getBoundingClientRect();
          const filteredVisible = lv.bottom <= cr.bottom + 2 && lv.top >= cr.top - 2;
          return {button: !!btn, before, after, lastVisible, filteredCount: vis.length, filteredVisible};
        }""")
        checks.update(res)
        ok = (res["button"] and res["before"]["sh"] > res["before"]["ch"]
              and res["after"]["top"] > 0
              and res["after"]["top"] + res["after"]["ch"] >= res["after"]["sh"] - 2
              and res["lastVisible"] and res["filteredCount"] >= 1 and res["filteredVisible"])
        if not ok:
            errors.append(f"scroll-to-end behavior invalid: {res}")
        checks["js_errors"] = errs
        errors.extend(f"js: {e}" for e in errs)
        browser.close()
    result = "PASS" if not errors else "FAIL"
    OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("CHAT SCROLL CHECK:", result)
    for k in ("absent_when_empty", "before", "after", "lastVisible", "filteredCount", "filteredVisible"):
        print(" ", k, "=>", checks.get(k))
    for e in errors:
        print("  ERROR:", e)
    return 0 if result == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
