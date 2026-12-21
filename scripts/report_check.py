"""Проверка текстового отчёта: дата формирования и полнота содержимого.

Сценарий: заморозить Date на 2026-12-22 02:47, вызвать reportText() и
showReport(); проверить:
- первая строка «FIDUCE AGRO — отчёт», вторая — «Дата формирования: 22.12.2026 02:47»;
- сохранены регион/сезон, данные, поля, итоги, сценарии, три проверки и ограничения;
- textarea в модалке «Отчёт» содержит тот же текст;
- скачивание TXT использует датированное имя и тот же текст.

Отчёт: docs/reports/report.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "report.json"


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
        res = page.evaluate("""() => {
          const RealDate = Date;
          const fixed = new RealDate(2026, 11, 22, 2, 47, 0).getTime();
          window.Date = class extends RealDate {
            constructor(...a) { super(...(a.length ? a : [fixed])); }
            static now() { return fixed; }
          };
          const text = reportText();
          go('reports');
          showReport();
          const shown = document.querySelector('#dialog .modal textarea')?.value || '';
          let captured = null;
          const orig = downloadText;
          window.downloadText = (name, t) => { captured = {name, text: t}; };
          const btn = [...document.querySelectorAll('#dialog button')].find(b => b.textContent.includes('Скачать TXT'));
          if (btn) btn.click();
          window.downloadText = orig;
          window.Date = RealDate;
          closeModal(true);
          return {text, shown, captured, lines: text.split('\\n')};
        }""")
        txt = res["text"]
        lines = res["lines"]
        checks["first_lines"] = lines[:3]
        checks["has_all_sections"] = {
            "region": "учебные" in txt or "введённые" in txt,
            "fields": "база:" in txt,
            "total": "Всего:" in txt,
            "scenarios": "Сценарии:" in txt,
            "checks": txt.count("| пройдена") + txt.count("| не пройдена") == 3,
            "limits": "Ограничения:" in txt,
        }
        checks["modal_matches"] = res["shown"] == txt
        checks["download"] = {"name": res["captured"]["name"] if res["captured"] else None,
                              "same_text": bool(res["captured"] and res["captured"]["text"] == txt)}
        if lines[:2] != ["FIDUCE AGRO — отчёт", "Дата формирования: 22.12.2026 02:47"]:
            errors.append(f"bad report header: {lines[:2]}")
        if not all(checks["has_all_sections"].values()):
            errors.append(f"report missing sections: {checks['has_all_sections']}")
        if not checks["modal_matches"]:
            errors.append("modal textarea differs from reportText()")
        if not (checks["download"]["name"] == "fiduce-report-20261222-0247.txt" and checks["download"]["same_text"]):
            errors.append(f"report download mismatch: {checks['download']}")
        checks["js_errors"] = errs
        errors.extend(f"js: {e}" for e in errs)
        browser.close()
    result = "PASS" if not errors else "FAIL"
    OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("REPORT CHECK:", result)
    for k, v in checks.items():
        print(" ", k, "=>", str(v)[:180])
    for e in errors:
        print("  ERROR:", e)
    return 0 if result == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
