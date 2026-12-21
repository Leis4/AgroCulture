"""Проверка экспорта истории чата советника в TXT (офлайн HTML, file://).

Проверяет: кнопка «Скачать чат (TXT)» появляется только при непустом чате;
`chatText()` содержит заголовок, профиль, регион, число сообщений, все вопросы и
ответы в порядке диалога; `downloadText` вызывается с именем `fiduce-chat-YYYYMMDD-HHMM.txt`
и MIME text/plain; экспорт не мутирует состояние и историю.

Отчёт: docs/reports/chat_export.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "chat_export.json"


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
        empty = page.evaluate("""() => {
          go('assistant');
          return [...document.querySelectorAll('#screen button')].some(b => b.textContent.includes('Скачать чат'));
        }""")
        checks["no_export_button_when_empty"] = not empty
        if empty:
            errors.append("export button visible with empty chat")
        page.evaluate("""async () => {
          await askForm({preventDefault(){}, target:{q:{value:'Что показывает NDVI?'}}});
          await askForm({preventDefault(){}, target:{q:{value:'Какая кислотность почвы оптимальна?'}}});
          go('assistant');
        }""")
        page.wait_for_timeout(80)
        res = page.evaluate("""() => {
          const before = JSON.stringify(state.chat);
          const RealDate = Date;
          const fixed = new RealDate(2026, 11, 22, 2, 5, 0).getTime();
          window.Date = class extends RealDate {
            constructor(...a) { super(...(a.length ? a : [fixed])); }
            static now() { return fixed; }
          };
          let captured = null;
          const orig = downloadText;
          window.downloadText = (name, text, type) => { captured = {name, text, type: type || 'text/plain'}; };
          const btn = [...document.querySelectorAll('#screen button')].find(b => b.textContent.includes('Скачать чат (TXT)'));
          if (btn) btn.click();
          window.downloadText = orig;
          window.Date = RealDate;
          return {button: !!btn, captured, before, after: JSON.stringify(state.chat),
                  shown: document.querySelectorAll('#chatlog .chatpair').length};
        }""")
        cap = res.get("captured") or {}
        text = cap.get("text", "")
        checks["download_invocation"] = {"button": res.get("button"), "name": cap.get("name"), "type": cap.get("type"),
                                         "bytes": len(text.encode("utf-8"))}
        ok = (res.get("button") and cap.get("name") == "fiduce-chat-20261222-0205.txt" and cap.get("type") == "text/plain"
              and "Fiduce Agro — история чата" in text and "Профиль:" in text and "Регион:" in text
              and "Сообщений: 2" in text and "1. Вопрос: Что показывает NDVI?" in text
              and "2. Вопрос: Какая кислотность почвы оптимальна?" in text
              and "Источник:" in text and "Ограничения:" in text
              and res.get("before") == res.get("after"))
        if not ok:
            errors.append(f"chat export content invalid: {str(text)[:300]}")
        checks["content_checks"] = {
            "header": "Fiduce Agro — история чата" in text,
            "questions_ordered": text.find("Что показывает NDVI?") < text.find("Какая кислотность почвы оптимальна?"),
            "has_sources": "Источник:" in text,
            "state_untouched": res.get("before") == res.get("after"),
        }
        checks["js_errors"] = errs
        errors.extend(f"js: {e}" for e in errs)
        browser.close()
    result = "PASS" if not errors else "FAIL"
    OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("CHAT EXPORT CHECK:", result)
    for k, v in checks.items():
        print(" ", k, "=>", str(v)[:150])
    for e in errors:
        print("  ERROR:", e)
    return 0 if result == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
