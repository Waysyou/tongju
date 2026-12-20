"""Opt-in live Spark smoke check. Needs the real server on 127.0.0.1:8088.

Uses temporary application data and self-created examples, never user projects.
Writes observations, not an accuracy benchmark. No mock model responses.
"""
from __future__ import annotations

import ipaddress
import json
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tongju.documents import read_document
from tongju.engine import model_status
from tongju.server import App, new_project


def main():
    report = {"at": datetime.now().astimezone().isoformat(), "type": "live-model-smoke",
              "endpoint": "http://127.0.0.1:8088/v1", "network_destinations": []}
    stop_sampling = threading.Event()
    report["gpu_samples"] = []

    def sample_gpu():
        while not stop_sampling.is_set():
            try:
                observation = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,utilization.gpu,power.draw",
                                              "--format=csv,noheader,nounits"], capture_output=True,
                                             text=True, timeout=5)
                values = observation.stdout.strip().splitlines()[0].split(",")
                report["gpu_samples"].append({"at": time.time(), "total_used_mib": float(values[0]),
                                              "utilization_percent": float(values[1]), "gpu_power_w": float(values[2])})
            except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
                pass
            stop_sampling.wait(2)

    sampler = threading.Thread(target=sample_gpu, daemon=True)
    sampler.start()
    original_connect = socket.socket.connect

    def loopback_only(sock, address):
        host = address[0]
        if host != "localhost" and not ipaddress.ip_address(host).is_loopback:
            raise RuntimeError("Smoke check blocked a non-loopback connection")
        destination = f"{host}:{address[1]}"
        if destination not in report["network_destinations"]:
            report["network_destinations"].append(destination)
        return original_connect(sock, address)

    socket.socket.connect = loopback_only
    try:
        report["model_status"] = model_status(report["endpoint"])
        if not report["model_status"]["available"]:
            raise RuntimeError("Start the local model before running this smoke check")
        with tempfile.TemporaryDirectory(prefix="tongju-live-") as folder:
            app = App(folder)
            project = new_project("真实 Spark 自建示例验收")
            project["documents"] = [read_document(p.name, p.read_bytes()) for p in sorted((ROOT / "examples").iterdir())
                                    if p.suffix.lower() in {".docx", ".xlsx", ".txt"}]
            app.store.save(project)

            def wait(job, limit=240):
                deadline = time.monotonic() + limit
                while time.monotonic() < deadline:
                    current = app.jobs[job["id"]]
                    if current["status"] != "running":
                        return app.job_view(current)
                    time.sleep(0.05)
                raise TimeoutError("Live job did not finish within smoke-check limit")

            rules = wait(app.analyze(project["id"], False))
            p = app.store.get(project["id"])
            report["rules"] = {"job": rules, "analysis": p["analysis"],
                               "findings": [{"key": f["key"], "origin": f["origin"]} for f in p["findings"]]}
            print("RULES", json.dumps(report["rules"], ensure_ascii=False), flush=True)
            job = app.analyze(project["id"], True)
            report["ai_job"] = wait(job)
            p = app.store.get(project["id"])
            report["ai"] = {"analysis": p["analysis"], "facts": p["facts"], "findings": p["findings"]}
            print("REAL_AI", json.dumps({"job": report["ai_job"], "analysis": p["analysis"],
                  "findings": [{"key": f["key"], "origin": f["origin"]} for f in p["findings"]]}, ensure_ascii=False), flush=True)

            # Cancel a second real application request, then retry immediately.
            job = app.analyze(project["id"], True)
            time.sleep(0.75)
            started = time.perf_counter()
            app.jobs[job["id"]]["cancel"].set()
            report["cancel"] = {"job": wait(job, 10), "seconds_to_terminal_state": round(time.perf_counter()-started, 3)}
            print("CANCEL", json.dumps(report["cancel"], ensure_ascii=False), flush=True)
            retry = app.analyze(project["id"], True)
            report["retry"] = {"job": wait(retry), "analysis": app.store.get(project["id"])["analysis"]}
            print("RETRY", json.dumps(report["retry"], ensure_ascii=False), flush=True)
            app.store.db.close()
        report["pass"] = (report["ai_job"]["status"] == "done" and
                          any(f["key"] == "参与人数" and f["origin"] == "spark" for f in report["ai"]["findings"]) and
                          report["cancel"]["job"]["status"] == "cancelled" and report["retry"]["job"]["status"] == "done")
        return 0 if report["pass"] else 1
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        report["pass"] = False
        print(report["error"], flush=True)
        return 1
    finally:
        stop_sampling.set()
        sampler.join(timeout=6)
        socket.socket.connect = original_connect
        output = ROOT / "output" / "verification"
        output.mkdir(parents=True, exist_ok=True)
        (output / "live-model.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
