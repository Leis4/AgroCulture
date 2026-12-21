"""Проверка экспорта полей в CSV (офлайн HTML, file://).

Проверяет: delimiter `;`, BOM UTF-8, CRLF, заголовки колонок, по строке на
поле, экранирование `;`/кавычек в названии поля, согласованность чисел с
`calc(f)`, MIME `text/csv;charset=utf-8`, имя `fiduce-fields-YYYYMMDD-HHMM.csv`, отсутствие
мутации состояния.

Отчёт: docs/reports/fields_export.json.
"""
from __future__ import annotations

import csv
import io
import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "fields_export.json"


def main() -> int:
    errors: list[str] = []
    checks: dict[str, object] = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
        errs: list[str] = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(HTML.resolve().as_uri())
        page.wait_for_timeout(150)
        res = page.evaluate("""() => {
          state.fields[0].name = 'Поле; "тест"';
          save();
          go('reports');
          const before = JSON.stringify(state);
          const RealDate = Date;
          const fixed = new RealDate(2026, 11, 22, 2, 5, 0).getTime();
          window.Date = class extends RealDate {
            constructor(...a) { super(...(a.length ? a : [fixed])); }
            static now() { return fixed; }
          };
          let cap = null;
          const orig = downloadText;
          window.downloadText = (name, text, type) => { cap = {name, text, type}; };
          const btn = [...document.querySelectorAll('#screen button')].find(b => b.textContent.includes('Поля CSV'));
          if (btn) btn.click();
          window.downloadText = orig;
          window.Date = RealDate;
          return {button: !!btn, cap, same: before === JSON.stringify(state),
                  fields: state.fields.map(f => ({name: f.name, y: calc(f).y, t: calc(f).t}))};
        }""")
        cap = res.get("cap") or {}
        raw = cap.get("text", "")
        lines = raw.replace("\r\n", "\n").strip("\n").split("\n")
        checks["invocation"] = {"button": res.get("button"), "name": cap.get("name"), "type": cap.get("type"),
                                "bom": raw.startswith("\ufeff"), "crlf": "\r\n" in raw, "rows": len(lines),
                                "bytes": len(raw.encode("utf-8"))}
        ok = (res.get("button") and cap.get("name") == "fiduce-fields-20261222-0205.csv"
              and cap.get("type") == "text/csv;charset=utf-8" and raw.startswith("\ufeff") and "\r\n" in raw
              and len(lines) == 3 and res.get("same"))
        header = lines[0].lstrip("\ufeff") if lines else ""
        checks["header"] = header
        if header.count(";") != 11:
            ok = False
        # Экранирование названия поля с `;` и кавычками + числа совпадают с calc(f).
        parsed = list(csv.reader(io.StringIO(raw.lstrip("\ufeff")), delimiter=";"))
        checks["parsed_rows"] = len(parsed)
        if len(parsed) != 3 or len(parsed[1]) != 12:
            ok = False
        elif res.get("fields"):
            f0 = res["fields"][0]
            row = parsed[1]
            checks["escaped_name"] = row[0]
            if row[0] != 'Поле; "тест"' or row[2] != "120" or abs(float(row[3]) - f0["y"]) > 1e-9:
                ok = False
            if abs(float(row[4]) - f0["t"]) > 1e-9:
                ok = False
        if not ok:
            errors.append(f"CSV export invalid: {checks}")
        checks["state_untouched"] = res.get("same")
        checks["js_errors"] = errs
        errors.extend(f"js: {e}" for e in errs)
        browser.close()
    result = "PASS" if not errors else "FAIL"
    OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("FIELDS EXPORT CHECK:", result)
    print(" ", checks.get("invocation"))
    for e in errors:
        print("  ERROR:", e)
    return 0 if result == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
