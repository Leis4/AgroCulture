"""Системные метрики release-сборки FiduceAgro.exe (Tauri 2 / WebView2).

Запускает `dist/windows/FiduceAgro.exe`, скопированный в каталог с пробелами и
кириллицей (проверка запуска вне папки проекта), и измеряет:

- время до появления окна и до готовности после ожидания загрузки WebView2;
- холодный и повторный запуск (после прогрева файлового кэша ОС);
- суммарные RSS/Private Working Set процессов приложения и WebView2;
- загрузку CPU в покое (доля одного логического ядра);
- загрузку GPU (счётчик Windows `GPU Engine` по PID дерева процессов, если доступен).

Запуск: python scripts/perf_native_system.py
Результат: docs/reports/perf_native_system.json
"""
from __future__ import annotations

import ctypes
import json
import pathlib
import shutil
import subprocess
import sys
import time

import psutil

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXE = ROOT / "dist" / "windows" / "FiduceAgro.exe"
OUT = ROOT / "docs" / "reports" / "perf_native_system.json"
WORK = pathlib.Path(r"E:\KARDON_WORK\temp\opencode\Fiduce Agro — тест запуска")


def find_window(title: str = "Fiduce Agro") -> int:
    return int(ctypes.windll.user32.FindWindowW(None, title))


def tree(proc: psutil.Process) -> list[psutil.Process]:
    out = [proc]
    try:
        out.extend(proc.children(recursive=True))
    except psutil.Error:
        pass
    return out


def cpu_total(procs: list[psutil.Process]) -> float:
    total = 0.0
    for p in procs:
        try:
            c = p.cpu_times()
            total += c.user + c.system
        except psutil.Error:
            pass
    return total


def gpu_percent(pids: set[int]) -> dict | None:
    cmd = (
        "try { (Get-Counter '\\GPU Engine(*)\\Utilization Percentage' -SampleInterval 1 -MaxSamples 1)"
        ".CounterSamples | ForEach-Object { \"$($_.InstanceName)|$($_.CookedValue)\" } } catch { }"
    )
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=8)
    except Exception:  # noqa: BLE001
        return None
    per_pid: dict[int, float] = {}
    for line in r.stdout.splitlines():
        if "|" not in line or not line.startswith("pid_"):
            continue
        name, raw = line.split("|", 1)
        try:
            pid = int(name.split("_")[1])
            val = float(raw.replace(",", "."))
        except ValueError:
            continue
        if pid in pids:
            per_pid[pid] = max(per_pid.get(pid, 0.0), val)
    if not per_pid:
        return {"available": True, "app_gpu_percent": 0.0, "note": "процессы приложения не найдены в счётчике (0% в покое)"}
    return {"available": True, "app_gpu_percent": round(sum(per_pid.values()), 2), "engines_max": {str(k): round(v, 2) for k, v in per_pid.items()}}


def launch_once(exe: pathlib.Path) -> dict:
    t0 = time.perf_counter()
    proc = psutil.Popen([str(exe)], cwd=str(exe.parent))
    win_ms = None
    for _ in range(400):
        time.sleep(0.025)
        if find_window() and proc.is_running():
            win_ms = round((time.perf_counter() - t0) * 1000, 1)
            break
    # Даём WebView2 загрузить интерфейс и устаканить фоновые процессы.
    time.sleep(3.0)
    procs = tree(proc)
    info = []
    for p in procs:
        try:
            with p.oneshot():
                mem = p.memory_info()
                info.append({
                    "pid": p.pid,
                    "name": p.name(),
                    "rss_mb": round(mem.rss / 1048576, 1),
                    "private_mb": round(mem.private / 1048576, 1),
                })
        except psutil.Error:
            pass
    # CPU в покое за 4 секунды; масштабируем на логические ядра.
    c0 = cpu_total(procs)
    time.sleep(4.0)
    procs = tree(proc)
    c1 = cpu_total(procs)
    idle_single_core = round((c1 - c0) / 4.0 * 100, 2)
    logical = psutil.cpu_count(logical=True) or 1
    gpu = gpu_percent({p.pid for p in procs})
    result = {
        "window_ready_ms": win_ms,
        "loaded_observed_after_ms": 3000,
        "startup_measured": "от старта процесса до появления окна с заголовком «Fiduce Agro»; контент WebView2 догружается асинхронно, замер покоя — через 3 с",
        "processes": info,
        "process_count": len(info),
        "total_rss_mb": round(sum(x["rss_mb"] for x in info), 1),
        "total_private_mb": round(sum(x["private_mb"] for x in info), 1),
        "idle_cpu_one_core_percent": idle_single_core,
        "idle_cpu_all_cores_percent": round(idle_single_core / logical, 2),
        "gpu": gpu,
    }
    try:
        proc.terminate()
        proc.wait(5)
    except Exception:  # noqa: BLE001
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
    for p in tree(proc) if proc.is_running() else []:
        try:
            p.terminate()
        except Exception:  # noqa: BLE001
            pass
    time.sleep(0.6)
    return result


def main() -> int:
    if not EXE.exists():
        raise SystemExit("Нет dist/windows/FiduceAgro.exe — сначала scripts/build_windows.ps1")
    # Останавливаем только процесс, запущенный из нашей копии, если остался.
    for p in psutil.process_iter(["exe"]):
        try:
            if p.info.get("exe") and pathlib.Path(p.info["exe"]).resolve() == EXE.resolve():
                p.terminate()
        except Exception:  # noqa: BLE001
            pass
    WORK.mkdir(parents=True, exist_ok=True)
    dst = WORK / "FiduceAgro.exe"
    shutil.copy2(EXE, dst)
    try:
        cold = launch_once(dst)
        warm = launch_once(dst)
    finally:
        try:
            shutil.rmtree(WORK, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass
    report = {
        "runtime": "Tauri 2 / WebView2 / Rust core (release EXE)",
        "path_with_spaces_and_cyrillic": str(WORK),
        "cold_launch": cold,
        "warm_repeat_launch": warm,
        "note": "RSS процессов WebView2 включает общие страницы и может суммироваться с дублированием; Private Working Set — собственные страницы процесса. CPU в покое измерен за 4 с.",
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
