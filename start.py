"""Start the local workbench, and the bundled model when present."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib import request

ROOT = Path(__file__).resolve().parent


def probe(url):
    try:
        opener = request.build_opener(request.ProxyHandler({}))
        with opener.open(url, timeout=1) as response:
            return json.load(response)
    except Exception:
        return None


def windows_process_alive(pid):
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return False
    try:
        code = wintypes.DWORD()
        return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value == 259)
    finally:
        kernel.CloseHandle(handle)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--rules-only", action="store_true")
    args = parser.parse_args()
    data = ROOT / "data"
    data.mkdir(exist_ok=True)
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    children = []
    app_url = "http://127.0.0.1:8792"
    running = probe(app_url + "/api/state")
    if running and "projects" in running and "version" in running:
        print("同据工作台已经在运行。")
    elif running:
        print("8792端口已有其他服务，请使用 python -m tongju.server --port 8793 --open 启动。")
        return 1
    else:
        with (data / "workbench.log").open("ab") as log:
            process = subprocess.Popen([sys.executable, "-u", "-m", "tongju.server"], cwd=ROOT,
                                       stdout=log, stderr=log, creationflags=flags)
        children.append({"kind": "workbench", "pid": process.pid})
        for _ in range(40):
            if probe(app_url + "/api/state"):
                break
            if process.poll() is not None:
                print("工作台启动失败，请查看 data/workbench.log。")
                return 1
            time.sleep(0.15)
        else:
            print("工作台启动尚未完成，请查看 data/workbench.log。")
            return 1
    model_receipt = ROOT / "runtime" / "verified-artifacts.json"
    if not args.rules_only and model_receipt.exists():
        if probe("http://127.0.0.1:8088/v1/models"):
            print("本地模型已经在运行。")
        else:
            old = {}
            try:
                old = json.loads((data / "started-processes.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            active_model = old.get("model_pid")
            existing_alive = False
            if active_model and os.name == "nt":
                try:
                    # Read-only existence check; never terminate an unrelated process.
                    existing_alive = windows_process_alive(active_model)
                except (OSError, ValueError):
                    pass
            if existing_alive:
                print("模型组件已启动，仍在加载，请稍后检测连接。")
            else:
                with (data / "model.log").open("ab") as log:
                    process = subprocess.Popen([sys.executable, "-u", "tools/run_model.py"], cwd=ROOT,
                                               stdout=log, stderr=log, creationflags=flags)
                children.append({"kind": "model", "pid": process.pid})
                print("已启动本地模型组件，加载可能需要几十秒。")
    elif not args.rules_only:
        print("模型尚未下载；规则核对可以直接使用。首次准备AI：python tools/setup_spark.py")
    receipt = {"started_at": time.strftime("%Y-%m-%d %H:%M:%S"), "children": children}
    for child in children:
        if child["kind"] == "model":
            receipt["model_pid"] = child["pid"]
    if receipt.get("model_pid") or not (data / "started-processes.json").exists():
        (data / "started-processes.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(f"同据工作台：{app_url}")
    if not args.no_browser:
        webbrowser.open(app_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
