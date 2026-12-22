"""Проверка поиска по истории чата советника (офлайн HTML, file://).

После двух вопросов (NDVI и pH) в чате 2 пары сообщений. Поиск:
- «NDVI» → 1 из 2;
- «кислотность» → 1 из 2;
- «нет такого» → 0 из 2, info «Найдено: 0 из 2»;
- пустой запрос → снова 2 из 2, info пуст;
- скрытые пары имеют hidden=true и display:none (реально не видны);
- кнопка «Очистить поиск» видна только при непустом запросе, сбрасывает
  фильтр и подсветку, возвращает фокус в поле и скрывается;
- запрос хранится в sessionStorage `fiduce-chat-query`: после reload и
  перехода в советник поле, фильтр, подсветка и кнопка восстанавливаются;
  клик по кнопке очищает ключ, фильтр, подсветку и поле.

Отчёт: docs/reports/chat_search.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "chat_search.json"


def counts(page) -> dict:
    return page.evaluate("""() => {
      const pairs = [...document.querySelectorAll('#chatlog .chatpair')];
      const b = document.getElementById('chatSearchClear');
      return {total: pairs.length,
              visible: pairs.filter(p => p.hidden === false && getComputedStyle(p).display !== 'none').length,
              text: (document.getElementById('chatFilterInfo')?.textContent || ''),
              clearShown: !!(b && b.style.display !== 'none' && getComputedStyle(b).display !== 'none')};
    }""")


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
        page.evaluate("""async () => {
          go('assistant');
          await askForm({preventDefault(){}, target:{q:{value:'Что показывает NDVI?'}}});
          await askForm({preventDefault(){}, target:{q:{value:'Какая кислотность почвы оптимальна?'}}});
        }""")
        page.wait_for_timeout(80)
        for q, expected_visible, expected_text in [
            ("NDVI", 1, "Найдено: 1 из 2"),
            ("кислотность", 1, "Найдено: 1 из 2"),
            ("нет такого запроса", 0, "Найдено: 0 из 2"),
            ("", 2, ""),
        ]:
            page.locator("#chatSearch").fill(q)
            page.wait_for_timeout(30)
            c = counts(page)
            checks[f"query::{q or '(empty)'}"] = c
            if (c["total"] != 2 or c["visible"] != expected_visible or c["text"] != expected_text
                    or c["clearShown"] != bool(q.strip())):
                errors.append(f"filter failed for {q!r}: {c}")
        # Кнопка «Очистить поиск»: видна при запросе, сбрасывает фильтр и фокус.
        page.locator("#chatSearch").fill("NDVI")
        page.wait_for_timeout(30)
        page.locator("#chatSearchClear").click()
        page.wait_for_timeout(30)
        cleared = counts(page)
        cleared_focus = page.evaluate("() => ({tag: document.activeElement?.tagName, id: document.activeElement?.id, value: document.getElementById('chatSearch')?.value})")
        checks["clear_button"] = {"counts": cleared, "focus": cleared_focus,
                                  "marks": page.evaluate("() => document.querySelectorAll('#chatlog mark').length")}
        if cleared != {"total": 2, "visible": 2, "text": "", "clearShown": False}:
            errors.append(f"clear button filter wrong: {cleared}")
        if cleared_focus.get("id") != "chatSearch" or cleared_focus.get("value") != "":
            errors.append(f"clear button focus/value wrong: {cleared_focus}")
        if checks["clear_button"]["marks"] != 0:
            errors.append("clear button did not remove highlight")
        # Подсветка найденных фрагментов в видимых сообщениях и её снятие.
        page.locator("#chatSearch").fill("NDVI")
        page.wait_for_timeout(30)
        hl = page.evaluate("""() => {
          const pairs = [...document.querySelectorAll('#chatlog .chatpair')];
          const visible = pairs.filter(p => !p.hidden);
          return {marks: document.querySelectorAll('#chatlog mark').length,
                  markText: [...document.querySelectorAll('#chatlog mark')].map(m => m.textContent),
                  visibleUserText: visible.map(p => p.querySelector('.message.user').textContent.trim()),
                  fullText: visible.map(p => p.querySelectorAll('.message')[1].textContent).join(' ').length};
        }""")
        checks["highlight"] = hl
        if hl["marks"] < 2 or any(t.lower() != "ndvi" for t in hl["markText"]):
            errors.append(f"highlight missing/wrong: {hl}")
        page.locator("#chatSearch").fill("")
        page.wait_for_timeout(30)
        cleared_marks = page.evaluate("() => document.querySelectorAll('#chatlog mark').length")
        checks["highlight_cleared"] = cleared_marks
        if cleared_marks != 0:
            errors.append(f"mark remained after clearing query: {cleared_marks}")
        restored = page.evaluate("() => [...document.querySelectorAll('#chatlog .chatpair .message.user')].map(e => e.textContent.trim())")
        if restored != ["Что показывает NDVI?", "Какая кислотность почвы оптимальна?"]:
            errors.append(f"text not restored after clear: {restored}")
        # Ввод с клавиатуры не должен терять фокус (нет перерисовки DOM).
        page.locator("#chatSearch").fill("")
        page.locator("#chatSearch").press_sequentially("NDVI", delay=5)
        page.wait_for_timeout(30)
        focus = page.evaluate("() => ({tag: document.activeElement?.tagName, id: document.activeElement?.id})")
        checks["keeps_focus_while_typing"] = focus
        if focus.get("id") != "chatSearch":
            errors.append(f"focus lost while typing: {focus}")
        c = counts(page)
        if c["visible"] != 1:
            errors.append(f"typing filter failed: {c}")
        # Запрос сохраняется в sessionStorage и восстанавливается после перезагрузки.
        page.reload()
        page.wait_for_timeout(150)
        page.evaluate("() => go('assistant')")
        page.wait_for_timeout(50)
        rq = page.evaluate("""() => {
          const pairs = [...document.querySelectorAll('#chatlog .chatpair')];
          return {stored: sessionStorage.getItem('fiduce-chat-query'),
                  value: document.getElementById('chatSearch')?.value || '',
                  visible: pairs.filter(p => getComputedStyle(p).display !== 'none').length,
                  info: document.getElementById('chatFilterInfo')?.textContent || '',
                  clearShown: (() => { const b = document.getElementById('chatSearchClear');
                    return !!(b && b.style.display !== 'none'); })(),
                  marks: document.querySelectorAll('#chatlog mark').length};
        }""")
        checks["restored_after_reload"] = rq
        if rq != {"stored": "NDVI", "value": "NDVI", "visible": 1, "info": "Найдено: 1 из 2",
                  "clearShown": True, "marks": 4}:
            errors.append(f"query restore wrong: {rq}")
        page.locator("#chatSearchClear").click()
        page.wait_for_timeout(30)
        rq_cleared = page.evaluate("""() => {
          const pairs = [...document.querySelectorAll('#chatlog .chatpair')];
          const b = document.getElementById('chatSearchClear');
          return {stored: sessionStorage.getItem('fiduce-chat-query'),
                  value: document.getElementById('chatSearch')?.value || '',
                  visible: pairs.filter(p => getComputedStyle(p).display !== 'none').length,
                  info: document.getElementById('chatFilterInfo')?.textContent || '',
                  clearShown: !!(b && b.style.display !== 'none'),
                  marks: document.querySelectorAll('#chatlog mark').length};
        }""")
        checks["cleared_after_reload"] = rq_cleared
        if rq_cleared != {"stored": None, "value": "", "visible": 2, "info": "",
                          "clearShown": False, "marks": 0}:
            errors.append(f"query clear after reload wrong: {rq_cleared}")
        checks["js_errors"] = errs
        errors.extend(f"js: {e}" for e in errs)
        browser.close()
    result = "PASS" if not errors else "FAIL"
    OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("CHAT SEARCH CHECK:", result)
    for k, v in checks.items():
        print(" ", k, "=>", str(v)[:130])
    for e in errors:
        print("  ERROR:", e)
    return 0 if result == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
