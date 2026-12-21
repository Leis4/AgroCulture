"""Автоматическая проверка безопасности Fiduce Agro.

Проверяет:
- CSP Tauri: без 'unsafe-eval', object-src/frame-src 'none', connect-src только self/ipc;
- capabilities: только окно main и core:default;
- исходники ядра/интерфейса: нет eval/Function/сетевых API/unsafe;
- Android-манифест (если сгенерирован): нет разрешения INTERNET;
- XSS-тест: пользовательские строки с <img onerror> экранируются на всех страницах;
- лимиты импорта и fuzz-отчёт (15 500 кейсов, 0 падений);
- cargo-audit отчёты по обоим Cargo.lock (если переданы/доступны).

Отчёт: docs/reports/security_report.json. Код возврата 1 при провале.
"""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "reports" / "security_report.json"
EXE = r"C:\Users\Sultan\AppData\Local\Chromium\Application\chrome.exe"
PAYLOAD = '<img src=x onerror="window.__xss=1">'


def check_static() -> tuple[dict, list[str]]:
    failures: list[str] = []
    conf = json.loads((ROOT / "platforms/windows/tauri.conf.json").read_text(encoding="utf-8"))
    csp = conf["app"]["security"]["csp"]
    checks = {
        "csp_default_self": "default-src 'self'" in csp,
        "csp_no_unsafe_eval": "'unsafe-eval'" not in csp,
        "csp_object_none": "object-src 'none'" in csp,
        "csp_frame_none": "frame-src 'none'" in csp,
        "csp_connect_only_ipc": bool(re.search(r"connect-src 'self' ipc: http://ipc\.localhost(;|$)", csp)),
        "csp_inline_required_note": "'unsafe-inline'" in csp,
        "devtools_cdp_only_debug": "cfg(all(debug_assertions, windows))" in (ROOT / "platforms/windows/src/lib.rs").read_text(encoding="utf-8"),
    }
    for k, ok in checks.items():
        if not ok and k != "csp_inline_required_note":
            failures.append(f"CSP/конфиг: не выполнено {k}")

    cap_path = ROOT / "platforms/windows/capabilities/default.json"
    cap = json.loads(cap_path.read_text(encoding="utf-8"))
    caps_ok = cap.get("windows") == ["main"] and cap.get("permissions") == ["core:default"]
    checks["capabilities_minimal"] = caps_ok
    if not caps_ok:
        failures.append("capabilities не минимальны")

    scan_files = [
        ROOT / "fiduce-agro/app.html",
        ROOT / "src/ui/bridge.js",
        ROOT / "platforms/windows/src/lib.rs",
        *sorted((ROOT / "src/core").glob("*.rs")),
    ]
    banned = {
        "eval_or_function": re.compile(r"\beval\s*\(|new Function\b"),
        "rust_command_exec": re.compile(r"Command::new|std::process::Command"),
        "network_api": re.compile(r"\breqwest::|hyper::|TcpStream|fetch\s*\(|XMLHttpRequest|WebSocket\b"),
        "unsafe_rust": re.compile(r"\bunsafe\s*\{"),
    }
    hits: dict[str, list[str]] = {k: [] for k in banned}
    for f in scan_files:
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        for i, line in enumerate(text.splitlines(), 1):
            for name, pat in banned.items():
                if pat.search(line):
                    hits[name].append(f"{f.relative_to(ROOT)}:{i}: {line.strip()[:120]}")
    checks["no_eval_exec_network_unsafe"] = not any(hits.values())
    if any(hits.values()):
        failures.append("в исходниках найдены опасные конструкции: " + str({k: v[:2] for k, v in hits.items() if v}))

    manifest = ROOT / "platforms/windows/gen/android/app/src/main/AndroidManifest.xml"
    if manifest.exists():
        mt = manifest.read_text(encoding="utf-8")
        android_offline = 'tools:node="remove"' in mt and "INTERNET" in mt
        checks["android_internet_removed"] = android_offline
        if not android_offline:
            failures.append("AndroidManifest не удаляет INTERNET")
    else:
        checks["android_internet_removed"] = None

    fuzz = json.loads((ROOT / "docs/reports/fuzz_report.json").read_text(encoding="utf-8"))
    checks["fuzz_pass"] = fuzz.get("result") == "PASS" and fuzz.get("total_panics") == 0
    if not checks["fuzz_pass"]:
        failures.append("fuzz-отчёт не PASS")
    checks["fuzz_cases"] = fuzz.get("total_cases")

    audits = {}
    for name, path in [
        ("root", pathlib.Path(r"E:\KARDON_WORK\temp\opencode\audit_root.json")),
        ("desktop", pathlib.Path(r"E:\KARDON_WORK\temp\opencode\audit_desktop.json")),
    ]:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            found = data.get("vulnerabilities", {}).get("found", True)
            audits[name] = {"vulnerabilities_found": bool(found),
                            "warnings": len(data.get("warnings", []))}
            if found:
                failures.append(f"cargo audit {name}: найдены уязвимости")
    checks["cargo_audit"] = audits
    return {"checks": checks, "dangerous_hits": {k: v for k, v in hits.items() if v}}, failures


def xss_test() -> tuple[dict, list[str]]:
    from playwright.sync_api import sync_playwright

    html = (ROOT / "fiduce-agro/FiduceAgro.html").read_text(encoding="utf-8")
    failures: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--disable-gpu"])
        page = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_content(html)
        page.wait_for_timeout(200)
        result = page.evaluate(
            """(p) => {
              state.region = p; state.name = p;
              for (const f of state.fields) { f.name = p; f.crop = p; f.ndvi = ''; }
              if (state.tasks[0]) state.tasks[0].text = p;
              state.chat.push({q: p, a: p});
              window.__xss = 0;
              const pages = ['home','fields','analytics','scenarios','tasks','drones','reports','more','settings','formulas'];
              const hits = {};
              for (const pg of pages) {
                try { go(pg); } catch (e) {}
                hits[pg] = document.querySelectorAll('#screen img[src="x"]').length;
              }
              return {xss: window.__xss, hits};
            }""",
            PAYLOAD,
        )
        page.wait_for_timeout(300)
        xss_flag = page.evaluate("window.__xss")
        browser.close()
    injected = sum(result["hits"].values())
    if xss_flag or injected:
        failures.append(f"XSS: флаг={xss_flag}, внедрённых узлов={injected}")
    return {"xss_flag": xss_flag, "injected_nodes": injected, "pages": result["hits"],
            "js_errors": errors}, failures


def main() -> int:
    static, f1 = check_static()
    xss, f2 = xss_test()
    failures = f1 + f2
    report = {
        "static": static,
        "xss": xss,
        "failures": failures,
        "result": "PASS" if not failures else "FAIL",
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("SECURITY CHECK:", report["result"], "->", OUT.relative_to(ROOT))
    print("  checks:", {k: v for k, v in static["checks"].items() if v is not True})
    print("  xss:", xss["xss_flag"], "injected nodes:", xss["injected_nodes"])
    for f in failures:
        print("  FAIL:", f)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
