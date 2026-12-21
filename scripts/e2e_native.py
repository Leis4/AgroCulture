r"""Нативный E2E-тест Fiduce Agro через CDP-порт отладочной сборки Tauri.

Запуск (PowerShell):
    python scripts/build_desktop_ui.py
    $env:CARGO_TARGET_DIR = "E:\KARDON_WORK\temp\opencode\agro-target"
    cargo build --manifest-path platforms/windows/Cargo.toml
    $env:FIDUCE_AGRO_CDP_PORT = "9333"
    Start-Process "$env:CARGO_TARGET_DIR\debug\FiduceAgro.exe"
    python scripts/e2e_native.py 9333

Скрипт проверяет мост window.AgroNative (Tauri invoke → Rust-ядро):
загрузку, commit_state, советника, ошибку импорта, сброс, реальное
редактирование формы поля, сохранение состояния после перезагрузки
страницы и отсутствие JS-ошибок. В конце состояние сбрасывается к демо.
Нужен пакет `websockets` (Python 3.10+).
"""
import json
import pathlib
import sys
import time
import urllib.request
import warnings

from websockets.sync.client import connect

warnings.filterwarnings("ignore", category=DeprecationWarning)

PORT = sys.argv[1] if len(sys.argv) > 1 else "9333"


def cdp_target():
    deadline = time.time() + 20
    last = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=2) as r:
                targets = json.load(r)
            pages = [t for t in targets if t.get("type") == "page" and t.get("url", "").startswith("http://tauri.localhost")]
            if pages:
                return pages[0]
        except Exception as exc:  # noqa: BLE001
            last = exc
        time.sleep(0.3)
    raise SystemExit(f"WebView2 CDP target not found on port {PORT}: {last}")


class Session:
    def __init__(self, ws_url):
        self.ws = connect(ws_url, max_size=32 * 1024 * 1024, open_timeout=20)
        self.next_id = 0
        self.events = []

    def call(self, method, **params):
        self.next_id += 1
        mid = self.next_id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv(timeout=30))
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            if "method" in msg:
                self.events.append(msg)

    def js(self, expression, await_promise=True):
        res = self.call(
            "Runtime.evaluate",
            expression=expression,
            awaitPromise=await_promise,
            returnByValue=True,
            userGesture=True,
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {json.dumps(res['exceptionDetails'], ensure_ascii=False)[:1500]}")
        return res.get("result", {}).get("value")

    def drain(self, seconds=0.5):
        end = time.time() + seconds
        while time.time() < end:
            try:
                msg = json.loads(self.ws.recv(timeout=0.1))
            except TimeoutError:
                continue
            if "method" in msg:
                self.events.append(msg)

    def errors(self):
        out = []
        for ev in self.events:
            m = ev["method"]
            if m == "Runtime.exceptionThrown":
                d = ev["params"].get("exceptionDetails", {})
                out.append(("exception", d.get("text", ""), d.get("exception", {}).get("description", "")))
            elif m == "Log.entryAdded":
                e = ev["params"].get("entry", {})
                if e.get("level") in ("error",):
                    out.append(("log", e.get("text", ""), e.get("url", "")))
            elif m == "Runtime.consoleAPICalled" and ev["params"].get("type") == "error":
                args = [a.get("value") or a.get("description", "") for a in ev["params"].get("args", [])]
                out.append(("console", " ".join(map(str, args)), ""))
        return out


def main():
    target = cdp_target()
    s = Session(target["webSocketDebuggerUrl"])
    s.call("Runtime.enable")
    s.call("Log.enable")
    s.call("Page.enable")
    s.call("Page.reload", ignoreCache=True)
    deadline = time.time() + 20
    ready = False
    while time.time() < deadline:
        s.drain(0.2)
        try:
            ready = s.js(
                "Boolean(window.AgroNative && window.AgroNative.available && document.querySelector('.app') && document.querySelectorAll('.card').length > 0 && document.getElementById('screen').innerText.length > 50)",
                await_promise=False,
            )
        except RuntimeError:
            ready = False
        if ready:
            break
    print("target:", target["title"], target["url"])
    print("ready:", ready)
    assert ready, "UI did not boot"

    info = s.js("window.AgroNative.info()")
    print("info:", json.dumps(info, ensure_ascii=False))
    assert info["name"] == "Fiduce Agro" and info["version"] == "0.9.0-rc.1"
    assert info["model_samples"] >= 1900 and info.get("model_version") == 2 and "Tauri" in info["runtime"]

    ui = s.js(
        """(() => ({
            title: document.title,
            heading: document.querySelector('.heading h1, h1')?.innerText,
            cards: document.querySelectorAll('.card').length,
            innerWidth: window.innerWidth,
            innerHeight: window.innerHeight,
            scrollWidth: document.documentElement.scrollWidth,
            navButtons: [...document.querySelectorAll('.side button, .side [role=button], .side a')].map(b => b.innerText.trim()).filter(Boolean).slice(0, 12),
            textLen: document.body.innerText.length
        }))()""",
        await_promise=False,
    )
    print("ui:", json.dumps(ui, ensure_ascii=False))
    assert ui["cards"] >= 3 and ui["scrollWidth"] <= ui["innerWidth"] + 1

    loaded = s.js("window.AgroNative.load()")
    print("loaded fields:", len(loaded["state"]["fields"]), "derived keys:", sorted(loaded["derived"].keys()))
    assert len(loaded["state"]["fields"]) > 0

    # Изменяем площадь первого поля через Rust-команду commit_state.
    res = s.js(
        """(async () => {
            const cur = await window.AgroNative.load();
            const s = cur.state;
            const id = String(s.fields[0].id);
            const beforeArea = s.fields[0].area;
            const beforeT = cur.derived.fields[id]['1'].t;
            s.fields[0].area = beforeArea + 12.5;
            const r = await window.AgroNative.commit(s);
            const back = await window.AgroNative.load();
            return {
                id, beforeArea, afterArea: r.state.fields[0].area,
                beforeT, afterT: r.derived.fields[id]['1'].t,
                reloadedArea: back.state.fields[0].area,
                same: Math.abs(r.state.fields[0].area - (beforeArea + 12.5)) < 1e-9
            };
        })()"""
    )
    print("commit:", json.dumps(res, ensure_ascii=False))
    assert res["same"] and abs(res["reloadedArea"] - (res["beforeArea"] + 12.5)) < 1e-9

    # Советник: ответ из Rust-ядра, ML v2 (уверенность/признаки), сущности и задача.
    ask = s.js(
        """(async () => {
            const cur = await window.AgroNative.load();
            const r = await window.AgroNative.ask(cur.state, "Добавь задачу: осмотреть поле 1 завтра");
            return { intent: r.intent, tool: r.tool, task_added: r.task_added, answer: r.answer, tasks: r.state.tasks.length,
                     history: r.state.chat.length, classification: r.classification, entities: r.entities, clarification: r.clarification };
        })()"""
    )
    print("ask:", json.dumps(ask, ensure_ascii=False)[:600])
    assert ask["answer"] and ask["intent"] == "task" and ask["task_added"]
    assert ask["classification"]["confidence"] > 0.9 and ask["classification"]["top_intent"] == "task"
    assert any(e["kind"] == "field" and e["value"] == "1" for e in ask["entities"])
    assert any(e["kind"] == "date" for e in ask["entities"])

    # Детерминированный запрос: деньги, высокая уверенность, доказательства словами.
    answer = s.js(
        """(async () => {
            const cur = await window.AgroNative.load();
            const r = await window.AgroNative.ask(cur.state, "а если засуха?");
            const m = await window.AgroNative.ask(cur.state, "сколько прибыли у первого поля");
            return { followup_intent: r.intent, followup_answer: r.answer, intent: m.intent,
                     confidence: m.classification.confidence, evidence: m.classification.evidence,
                     answer: m.answer, entities: m.entities };
        })()"""
    )
    print("answer:", json.dumps(answer, ensure_ascii=False)[:700])
    assert answer["intent"] == "money" and answer["confidence"] > 0.5
    assert answer["evidence"] and all(e[0].startswith("w:") for e in answer["evidence"])
    assert "выручка" in answer["answer"]
    assert answer["followup_intent"] not in ("unknown", "")

    # Управление задачей через советника (выполнить → вернуть).
    lifecycle = s.js(
        """(async () => {
            const cur = await window.AgroNative.load();
            const t = cur.state.tasks[cur.state.tasks.length - 1];
            const done = await window.AgroNative.ask(cur.state, `выполни задачу ${t.id}`);
            const open = await window.AgroNative.ask(done.state, `верни задачу ${t.id}`);
            const list = await window.AgroNative.ask(open.state, "покажи задачи");
            return { id: t.id, done_tool: done.tool, done_answer: done.answer, open_tool: open.tool,
                     list_intent: list.intent, list_has: list.answer.includes("#" + t.id) };
        })()"""
    )
    print("lifecycle:", json.dumps(lifecycle, ensure_ascii=False)[:500])
    assert lifecycle["done_tool"] == "tasks.toggle" and "выполненной" in lifecycle["done_answer"]
    assert lifecycle["open_tool"] == "tasks.toggle" and lifecycle["list_intent"] == "list" and lifecycle["list_has"]

    # Реальное редактирование формы в UI: меняем площадь и сохраняем через submit.
    ui_flow = s.js(
        """(async () => {
            await boot();
            go('fields');
            const form = document.querySelector('#screen form.card');
            if (!form) return { error: 'no field form' };
            const id = state.fields[0].id;
            const before = state.fields[0].area;
            form.querySelector('[name=area]').value = '77.5';
            form.requestSubmit();
            for (let i = 0; i < 100 && Math.abs(state.fields[0].area - 77.5) > 1e-9; i++) await new Promise(r => setTimeout(r, 50));
            await new Promise(r => setTimeout(r, 250));
            const back = await window.AgroNative.load();
            const rendered = document.querySelector('#screen form.card [name=area]')?.value;
            return {
                id, before, after: state.fields[0].area, persisted: back.state.fields[0].area,
                rendered, heading: document.querySelector('.heading h1')?.innerText
            };
        })()"""
    )
    print("ui flow:", json.dumps(ui_flow, ensure_ascii=False))
    assert ui_flow.get("after") == 77.5 and ui_flow.get("persisted") == 77.5 and ui_flow.get("rendered") in ("77.5", "77,5")

    # Перезапуск страницы: состояние должно подняться из Rust-хранилища.
    s.call("Page.reload", ignoreCache=True)
    deadline = time.time() + 20
    ready = False
    while time.time() < deadline:
        s.drain(0.2)
        try:
            ready = s.js(
                "Boolean(window.AgroNative && window.AgroNative.available && document.querySelector('.app') && Math.abs(state.fields[0].area - 77.5) < 1e-9)",
                await_promise=False,
            )
        except RuntimeError:
            ready = False
        if ready:
            break
    print("reloaded from Rust storage:", ready)
    assert ready, "persisted state was not loaded after reload"

    # Импорт некорректного JSON должен вернуть ошибку Rust-ядра.
    bad = s.js(
        """(async () => { try { await window.AgroNative.importState('{not json'); return 'no-error'; } catch (e) { return String(e); } })()"""
    )
    print("bad import error:", bad[:200])
    assert bad != "no-error"

    # Сброс к демо-состоянию.
    reset = s.js(
        """(async () => { const r = await window.AgroNative.reset(); return { fields: r.state.fields.length, history: r.state.chat.length }; })()"""
    )
    print("reset:", reset)
    assert reset["fields"] == len(loaded["state"]["fields"])
    print("boot after reset:", s.js("(async () => { await boot(); return { area: state.fields[0].area, history: state.chat.length }; })()"))

    # Клик по разделам навигации и проверка, что контент меняется без ошибок.
    nav = s.js(
        """(() => {
            const out = [];
            const btns = [...document.querySelectorAll('.side [data-page], .side button')];
            for (const b of btns.slice(0, 8)) {
                const label = b.innerText.trim().split('\\n')[0];
                b.click();
                out.push({ label, heading: document.querySelector('.heading h1, h1')?.innerText?.slice(0, 80) });
            }
            return out;
        })()""",
        await_promise=False,
    )
    print("nav:", json.dumps(nav, ensure_ascii=False)[:800])
    s.drain(0.6)

    # Возвращаемся на главную и снимаем финальный DOM-снимок.
    home = s.js(
        """(() => {
            const b = [...document.querySelectorAll('.side button, .side [data-page]')].find(x => /главн|обзор|домой/i.test(x.innerText));
            if (b) b.click();
            return { home: Boolean(b), cards: document.querySelectorAll('.card').length };
        })()""",
        await_promise=False,
    )
    print("home:", home)

    # Визуальный ML-бейдж в чате после вопроса через интерфейс.
    chat = s.js(
        """(async () => {
            go('assistant');
            const input = document.querySelector('.chatinput input[name=q]');
            input.value = 'сколько прибыли у первого поля';
            document.querySelector('.chatinput').requestSubmit();
            for (let i = 0; i < 80 && !document.querySelector('.mlmeta'); i++) await new Promise(r => setTimeout(r, 50));
            const badge = document.querySelector('.mlmeta')?.innerText || '';
            return { badge, has_money: badge.includes('money'), has_v2: badge.includes('ML v2') };
        })()"""
    )
    print("chat badge:", json.dumps(chat, ensure_ascii=False))
    assert chat["has_money"] and chat["has_v2"]

    # Производительность нативного моста: 100 вызовов ask/evaluate-цикла через IPC.
    perf = s.js(
        """(async () => {
            const cur = await window.AgroNative.load();
            const t0 = performance.now();
            for (let i = 0; i < 100; i++) await window.AgroNative.ask(cur.state, 'сколько прибыли у первого поля');
            const ask_ms = (performance.now() - t0) / 100;
            const t1 = performance.now();
            let change = JSON.parse(JSON.stringify(cur.state));
            for (let i = 0; i < 100; i++) { change.fields[0].area = 120 + (i % 7); await window.AgroNative.commit(change); }
            const commit_ms = (performance.now() - t1) / 100;
            const t2 = performance.now();
            await window.AgroNative.reset();
            const reset_ms = performance.now() - t2;
            return { ask_ms: +ask_ms.toFixed(2), commit_ms: +commit_ms.toFixed(2), reset_ms: +reset_ms.toFixed(2) };
        })()"""
    )
    print("native perf (ms/op):", perf)
    assert perf["ask_ms"] < 50 and perf["commit_ms"] < 200

    errs = s.errors()
    print("js errors:", len(errs))
    for e in errs[:10]:
        print("  ", e)
    assert not errs, f"JS errors: {errs[:3]}"

    s.call("Page.captureScreenshot", format="png")  # проверяем, что кадр доступен
    s.ws.close()
    report_path = pathlib.Path(__file__).resolve().parents[1] / "docs" / "reports" / "perf_native.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps({"runtime": info["runtime"], "model_version": info["model_version"],
                    "model_samples": info["model_samples"], "ipc_ms_per_op": perf,
                    "chat_badge": chat["badge"], "data_path": info["storage_path"]},
                   ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print("NATIVE_E2E_OK")


if __name__ == "__main__":
    main()
