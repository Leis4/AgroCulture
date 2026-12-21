"""Проверка визуальной регрессии интерфейса против утверждённого эталона.

Запускает fiduce-agro/FiduceAgro.html в Chromium (режим браузерного
предпросмотра, без native-моста), делает скриншоты desktop/mobile и
сравнивает их с docs/design-reference/baseline/*.png попиксельно.
"""
import json
import pathlib
import sys

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXE = r"C:\Users\Sultan\AppData\Local\Chromium\Application\chrome.exe"
BASELINE = ROOT / "docs" / "design-reference" / "baseline"
OUT = ROOT / "docs" / "design-reference" / "current"


def capture():
    html = (ROOT / "fiduce-agro" / "FiduceAgro.html").read_text(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    metrics = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--disable-gpu"])
        for name, w, h, mobile in [
            ("desktop-1440x1000", 1440, 1000, False),
            ("mobile-390x844", 390, 844, True),
        ]:
            ctx = browser.new_context(
                viewport={"width": w, "height": h},
                device_scale_factor=1,
                is_mobile=mobile,
                has_touch=mobile,
                # Эталон фиксирует конечное состояние дизайна: анимации входа
                # отключены системной настройкой reduced motion.
                reduced_motion="reduce",
            )
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.set_content(html)
            page.wait_for_timeout(400)
            page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
            metrics[name] = {
                "errors": errors,
                "total": page.evaluate("total()"),
                "css": page.evaluate("({sw:document.documentElement.scrollWidth,iw:innerWidth,sh:document.documentElement.scrollHeight})"),
            }
            ctx.close()
        browser.close()
    (OUT / "current-metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    return metrics


def main():
    metrics = capture()
    ok = True
    for name in ["desktop-1440x1000", "mobile-390x844"]:
        base = Image.open(BASELINE / f"{name}.png").convert("RGB")
        cur = Image.open(OUT / f"{name}.png").convert("RGB")
        if base.size != cur.size:
            print(f"[FAIL] {name}: размер изменился {base.size} -> {cur.size}")
            ok = False
            continue
        diff = ImageChops.difference(base, cur)
        bbox = diff.getbbox()
        changed = sum(1 for px in diff.getdata() if px != (0, 0, 0))
        total = base.size[0] * base.size[1]
        pct = changed / total * 100.0
        print(f"{name}: changed={changed} px ({pct:.4f}%), bbox={bbox}, errors={metrics[name]['errors']}")
        if changed != 0 or metrics[name]["errors"]:
            ok = False
    if not ok:
        print("VISUAL REGRESSION: FAIL")
        sys.exit(1)
    print("VISUAL REGRESSION: PASS (pixel-identical to approved baseline)")


if __name__ == "__main__":
    main()
