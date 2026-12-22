"""Проверка подтверждения удаления поля (офлайн HTML, file://).

Сценарий:
- кнопка «Удалить» в карточке поля открывает модалку «Удалить поле?»
  с названием поля и предупреждением об отмене через undo/Ctrl+Z;
- «Отмена» закрывает модалку и сохраняет оба поля;
- «Удалить» удаляет выбранное поле, показывает toast «Поле удалено»
  с кнопкой «Отменить»;
- кнопка «Отменить» в toast возвращает поле и исходный порядок;
- при единственном поле удаление блокируется toast-ом без модалки.

Отчёт: docs/reports/field_delete.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "reports" / "field_delete.json"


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
          const f0 = state.fields[0] || {};
          state.fields = [{...f0, id: 101, name: 'Поле Альфа'},
                          {...f0, id: 102, name: 'Поле Бета'}];
          await commit();
          go('fields');
        }""")
        page.wait_for_timeout(50)
        page.locator(".fieldtop .linkbtn").first.click()
        page.wait_for_timeout(30)
        modal_text = page.locator("#dialog .modal").inner_text()
        checks["modal_text"] = modal_text
        if "Удалить поле?" not in modal_text or "«Поле Альфа»" not in modal_text or "Ctrl+Z" not in modal_text:
            errors.append(f"modal text wrong: {modal_text!r}")
        page.locator("#dialog button", has_text="Отмена").click()
        page.wait_for_timeout(30)
        after_cancel = page.evaluate("""() => ({fields: state.fields.map(f => f.name),
          dialog: document.querySelectorAll('#dialog .overlay').length})""")
        checks["after_cancel"] = after_cancel
        if after_cancel != {"fields": ["Поле Альфа", "Поле Бета"], "dialog": 0}:
            errors.append(f"cancel wrong: {after_cancel}")
        page.locator(".fieldtop .linkbtn").first.click()
        page.wait_for_timeout(30)
        page.evaluate("() => document.querySelectorAll('.toast').forEach(e => e.remove())")
        page.locator("#dialog button.primary", has_text="Удалить").click()
        page.wait_for_timeout(80)
        after_delete = page.evaluate("""() => ({fields: state.fields.map(f => f.name),
          cards: document.querySelectorAll('.fieldtop h3').length,
          dialog: document.querySelectorAll('#dialog .overlay').length,
          toast: [...document.querySelectorAll('.toast')].map(e => e.textContent).pop() || '',
          toastBtn: [...document.querySelectorAll('.toast button')].map(b => b.textContent).pop() || ''})""")
        checks["after_delete"] = after_delete
        if after_delete != {"fields": ["Поле Бета"], "cards": 1, "dialog": 0,
                             "toast": "Поле удаленоОтменить", "toastBtn": "Отменить"}:
            errors.append(f"delete wrong: {after_delete}")
        page.locator(".toast button", has_text="Отменить").click()
        page.wait_for_timeout(50)
        after_undo = page.evaluate("""() => ({
          fields: state.fields.map(f => f.name),
          cards: document.querySelectorAll('.fieldtop h3').length,
          toastBtn: document.querySelectorAll('.toast button').length})""")
        checks["after_undo"] = after_undo
        if after_undo != {"fields": ["Поле Альфа", "Поле Бета"], "cards": 2, "toastBtn": 0}:
            errors.append(f"undo wrong: {after_undo}")
        page.evaluate("""() => {
          state.fields = [state.fields[0]];
          document.querySelectorAll('.toast').forEach(e => e.remove());
          render();
        }""")
        page.wait_for_timeout(30)
        page.locator(".fieldtop .linkbtn").first.click()
        page.wait_for_timeout(30)
        guard = page.evaluate("""() => ({fields: state.fields.length,
          dialog: document.querySelectorAll('#dialog .overlay').length,
          toast: [...document.querySelectorAll('.toast')].map(e => e.textContent).pop() || ''})""")
        checks["single_guard"] = guard
        if guard != {"fields": 1, "dialog": 0, "toast": "Оставьте хотя бы одно поле"}:
            errors.append(f"single field guard wrong: {guard}")
        checks["js_errors"] = errs
        errors.extend(f"js: {e}" for e in errs)
        browser.close()
    result = "PASS" if not errors else "FAIL"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"result": result, "checks": checks, "errors": errors},
                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("FIELD DELETE CHECK:", result)
    for k, v in checks.items():
        print(" ", k, "=>", str(v)[:150])
    for e in errors:
        print("  ERROR:", e)
    return 0 if result == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
