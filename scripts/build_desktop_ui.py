"""Сборка HTML для desktop-приложения (Tauri) из исходников прототипа.

Берёт fiduce-agro/app.html, встраивает изображения, model.json и мост
src/ui/bridge.js, пишет dist/desktop/index.html. Дизайн и разметка не
меняются — добавляется только слой интеграции с Rust-ядром.
"""
import base64
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "fiduce-agro"
OUT = ROOT / "dist" / "desktop" / "index.html"


def build(out: pathlib.Path, with_bridge: bool) -> None:
    html = (SRC / "app.html").read_text(encoding="utf-8")
    html = html.replace(
        "ART_DATA",
        "data:image/jpeg;base64," + base64.b64encode((SRC / "field-art.jpg").read_bytes()).decode(),
    )
    html = html.replace(
        "LOGO_DATA",
        "data:image/jpeg;base64," + base64.b64encode((SRC / "logo.jpg").read_bytes()).decode(),
    )
    html = html.replace("MODEL_DATA", (SRC / "model.json").read_text(encoding="utf-8"))
    html = html.replace(
        "KB_DATA",
        (ROOT / "knowledge" / "knowledge_base.json").read_text(encoding="utf-8").strip(),
    )
    if with_bridge:
        bridge = (ROOT / "src" / "ui" / "bridge.js").read_text(encoding="utf-8")
        html = html.replace("<script>", f"<script>{bridge}</script>\n<script>", 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8", newline="\n")
    print(f"Built {out.relative_to(ROOT)} ({len(html)} chars)")


if __name__ == "__main__":
    build(OUT, with_bridge=True)
    # Автономный офлайн-HTML для браузера/презентации (без Tauri-моста,
    # работает на встроенном JS-резерве).
    build(SRC / "FiduceAgro.html", with_bridge=False)
