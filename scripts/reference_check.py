"""Сверка текущего интерфейса с оригинальным утверждённым референсом.

Утверждённый эталон — `docs/design-reference/approved/FiduceAgro.html`
(обновлён под финальные требования Fiduce Agro 1.0: фирменное изображение
поля сохранено, поверх него — плавно деформирующиеся контурные линии полей
на SVG без градиентов). Если файла нет, используется
оригинал первого коммита `ade8c3a:fiduce-agro/FiduceAgro.html`.
Эталон и текущая сборка рендерятся в одинаковых
условиях (desktop 1440x1000 и mobile 390x844, reduced motion), затем попиксельно
сравниваются:
1) оригинал ↔ утверждённый baseline docs/design-reference/baseline/*.png;
2) текущий FiduceAgro.html ↔ оригинал;
3) текущий ↔ baseline.

Отчёт: docs/reports/reference_check.json. Код возврата 1 при любом отличии.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
ORIGINAL_COMMIT = "ade8c3a"
ORIGINAL_PATH = "fiduce-agro/FiduceAgro.html"
BASELINE = ROOT / "docs" / "design-reference" / "baseline"
OUT = ROOT / "docs" / "reports" / "reference_current"
REPORT = ROOT / "docs" / "reports" / "reference_check.json"
EXE = r"C:\Users\Sultan\AppData\Local\Chromium\Application\chrome.exe"
VIEWPORTS = [
    ("desktop-1440x1000", 1440, 1000, False),
    ("mobile-390x844", 390, 844, True),
]


def render(html: str, pages: dict, browser) -> dict:
    out = {}
    for name, w, h, mobile in VIEWPORTS:
        ctx = browser.new_context(
            viewport={"width": w, "height": h},
            device_scale_factor=1,
            is_mobile=mobile,
            has_touch=mobile,
            reduced_motion="reduce",
        )
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e, errs=errors: errs.append(str(e)))
        page.set_content(html)
        page.wait_for_timeout(400)
        path = pages / f"{name}.png"
        page.screenshot(path=str(path), full_page=True)
        out[name] = {
            "path": path,
            "errors": errors,
            "total": page.evaluate("total()"),
            "css": page.evaluate(
                "({sw:document.documentElement.scrollWidth,iw:innerWidth,sh:document.documentElement.scrollHeight})"
            ),
        }
        ctx.close()
    return out


def diff(a: pathlib.Path, b: pathlib.Path) -> dict:
    ia = Image.open(a).convert("RGB")
    ib = Image.open(b).convert("RGB")
    if ia.size != ib.size:
        return {"same_size": False, "size_a": ia.size, "size_b": ib.size, "changed_px": None}
    d = ImageChops.difference(ia, ib)
    changed = sum(1 for px in d.get_flattened_data() if px != (0, 0, 0))
    total = ia.size[0] * ia.size[1]
    return {
        "same_size": True,
        "changed_px": changed,
        "changed_percent": round(changed / total * 100, 4),
        "bbox": d.getbbox(),
        "identical": changed == 0,
    }


def main() -> int:
    approved = ROOT / "docs" / "design-reference" / "approved" / "FiduceAgro.html"
    if approved.exists():
        original_html = approved.read_text(encoding="utf-8")
    else:
        original_html = subprocess.check_output(
            ["git", "-C", str(ROOT), "show", f"{ORIGINAL_COMMIT}:{ORIGINAL_PATH}"]
        ).decode("utf-8")
    current_html = (ROOT / "fiduce-agro" / "FiduceAgro.html").read_text(encoding="utf-8")
    orig_dir = OUT / "original"
    cur_dir = OUT / "current"
    orig_dir.mkdir(parents=True, exist_ok=True)
    cur_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "original_commit": ORIGINAL_COMMIT,
        "original_path": ORIGINAL_PATH,
        "original_sha256": __import__("hashlib").sha256(original_html.encode()).hexdigest(),
        "current_sha256": __import__("hashlib").sha256(current_html.encode()).hexdigest(),
        "viewports": {},
        "failures": [],
    }
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--disable-gpu"])
        orig = render(original_html, orig_dir, browser)
        cur = render(current_html, cur_dir, browser)
        browser.close()
    for name, _, _, _ in VIEWPORTS:
        base = BASELINE / f"{name}.png"
        row = {
            "original_vs_baseline": diff(orig[name]["path"], base),
            "current_vs_original": diff(cur[name]["path"], orig[name]["path"]),
            "current_vs_baseline": diff(cur[name]["path"], base),
            "original_errors": orig[name]["errors"],
            "current_errors": cur[name]["errors"],
            "original_total": orig[name]["total"],
            "current_total": cur[name]["total"],
            "original_css": orig[name]["css"],
            "current_css": cur[name]["css"],
        }
        report["viewports"][name] = row
        for key in ["original_vs_baseline", "current_vs_original", "current_vs_baseline"]:
            if not row[key].get("identical"):
                report["failures"].append(f"{name}: {key} differs")
        if row["original_errors"] or row["current_errors"]:
            report["failures"].append(f"{name}: JS errors")
        if row["original_css"] != row["current_css"]:
            report["failures"].append(f"{name}: layout metrics changed")
        print(
            f"{name}: orig↔baseline={row['original_vs_baseline'].get('changed_px')} px, "
            f"cur↔orig={row['current_vs_original'].get('changed_px')} px, "
            f"cur↔baseline={row['current_vs_baseline'].get('changed_px')} px"
        )
    report["result"] = "PASS" if not report["failures"] else "FAIL"
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("REFERENCE CHECK:", report["result"], "->", REPORT.relative_to(ROOT))
    for f in report["failures"]:
        print("  FAIL:", f)
    return 0 if not report["failures"] else 1


if __name__ == "__main__":
    sys.exit(main())
