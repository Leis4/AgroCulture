"""Снимки всех страниц Fiduce Agro (desktop 1440×1000 и mobile 390×844).

Запуск: python scripts/capture_screens.py
Результат: docs/screenshots/{desktop,mobile}/<page>.png и docs/reports/screenshots_report.json.
Проверяет отсутствие JS-ошибок, горизонтального переполнения и успешный рендер
(заголовок и контент присутствуют на каждой странице).
"""
from __future__ import annotations

import json
import pathlib

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "fiduce-agro" / "FiduceAgro.html"
OUT = ROOT / "docs" / "screenshots"
REPORT = ROOT / "docs" / "reports" / "screenshots_report.json"
PAGES = [
    ("home", "Управление урожаем"),
    ("fields", "Поля"),
    ("analytics", "Аналитика"),
    ("scenarios", "Сценарии"),
    ("tasks", "Задачи"),
    ("drones", "Дроны"),
    ("reports", "Отчёты"),
    ("formulas", "Формулы"),
    ("assistant", "Советник"),
    ("settings", "Настройки"),
    ("more", "Ещё"),
    ("demo", "Демо-режим"),
]


def main() -> int:
    html = HTML.read_text(encoding="utf-8")
    report = {"pages": {}, "errors": []}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for device, viewport, mobile in [("desktop", {"width": 1440, "height": 1000}, False), ("mobile", {"width": 390, "height": 844}, True)]:
            target = OUT / device
            target.mkdir(parents=True, exist_ok=True)
            ctx = browser.new_context(viewport=viewport, is_mobile=mobile, has_touch=mobile, reduced_motion="reduce")
            page = ctx.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.set_content(html)
            page.wait_for_timeout(250)
            rows = []
            for slug, expected in PAGES:
                page.evaluate("(p) => go(p)", slug)
                page.wait_for_timeout(120)
                info = page.evaluate(
                    """() => ({ heading: document.querySelector('#screen .heading h1')?.textContent || '',
                       cards: document.querySelectorAll('#screen .card').length,
                       text: (document.querySelector('#screen')?.innerText || '').length,
                       overflow: document.documentElement.scrollWidth - window.innerWidth,
                       height: document.documentElement.scrollHeight })"""
                )
                path = target / f"{slug}.png"
                page.screenshot(path=str(path))
                row = {"page": slug, "expected": expected, "file": str(path.relative_to(ROOT)).replace("\\", "/"),
                       "bytes": path.stat().st_size, **info}
                rows.append(row)
                if info["text"] < 50:
                    report["errors"].append(f"{device}/{slug}: пустой контент")
                if info["overflow"] > 1:
                    report["errors"].append(f"{device}/{slug}: горизонтальное переполнение {info['overflow']}px")
                if expected.lower() not in info["heading"].lower():
                    report["errors"].append(f"{device}/{slug}: заголовок «{info['heading']}» не содержит «{expected}»")

            # Чат советника в браузерном (JS fallback) режиме: проверяем ML-бейдж.
            page.evaluate("() => go('assistant')")
            page.fill(".chatinput input[name=q]", "сколько прибыли у первого поля")
            page.evaluate("() => document.querySelector('.chatinput').requestSubmit()")
            page.wait_for_timeout(350)
            chat = page.evaluate(
                """() => ({ badge: document.querySelector('.mlmeta')?.innerText || '',
                           messages: document.querySelectorAll('#chatlog .message').length,
                           last: [...document.querySelectorAll('#chatlog .message')].slice(-1)[0]?.innerText?.slice(0, 120) || '' })"""
            )
            if "ML v2" not in chat["badge"] or "money" not in chat["badge"]:
                report["errors"].append(f"{device}: ML-бейдж в чате не сформирован: {chat['badge']!r}")
            chat_path = target / "assistant_chat.png"
            page.screenshot(path=str(chat_path))
            report["pages"][device] = {"viewport": viewport, "screens": rows, "chat": chat,
                                       "chat_screenshot": str(chat_path.relative_to(ROOT)).replace("\\", "/"),
                                       "js_errors": list(errors)}
            if errors:
                report["errors"] += [f"{device}: JS error: {e}" for e in errors]
            ctx.close()
        browser.close()
    report["result"] = "PASS" if not report["errors"] else "FAIL"
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    for device in ("desktop", "mobile"):
        rows = report["pages"][device]["screens"]
        print(f"{device}: {len(rows)} screens, total {sum(r['bytes'] for r in rows) // 1024} KB; "
              f"chat badge: {report['pages'][device]['chat']['badge'][:80]!r}; js errors: {len(report['pages'][device]['js_errors'])}")
        for r in rows:
            print(f"   {r['page']:10s} heading='{r['heading']}' cards={r['cards']:2d} text={r['text']:5d} overflow={r['overflow']} height={r['height']} bytes={r['bytes']}")
    print("SCREENSHOTS:", report["result"])
    for e in report["errors"][:10]:
        print("  ERROR:", e)
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
