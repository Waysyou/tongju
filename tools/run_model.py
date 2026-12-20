"""Launch only the bundled, verified Spark model on loopback."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    model = ROOT / "models" / "Spark-X2.5-4B-Q4_K_M.gguf"
    receipt = ROOT / "runtime" / "verified-artifacts.json"
    manifest = json.loads(receipt.read_text(encoding="utf-8")) if receipt.exists() else {}
    servers = list((ROOT / "runtime" / manifest.get("backend", "vulkan")).rglob("llama-server.exe"))
    if not servers or not model.exists() or not receipt.exists():
        print("本地模型组件尚未准备好。先运行：python tools/setup_spark.py")
        return 1
    print("启动本地 Spark-X2.5-4B Q4，地址 http://127.0.0.1:8088/v1", flush=True)
    args = [str(servers[0]), "--model", str(model), "--alias", "Spark-X2.5-4B", "--host", "127.0.0.1",
            "--port", "8088", "--ctx-size", "8192", "--parallel", "1", "--n-gpu-layers", "99",
            "--flash-attn", "on", "--cache-type-k", "q8_0", "--cache-type-v", "q8_0", "--jinja"]
    if manifest.get("backend") == "vulkan":
        device_output = subprocess.run([str(servers[0]), "--list-devices"], cwd=servers[0].parent,
                                       capture_output=True, text=True, errors="replace", timeout=20)
        for line in (device_output.stdout + device_output.stderr).splitlines():
            if "NVIDIA" in line and ":" in line:
                device_id = line.strip().split(":", 1)[0]
                if device_id.startswith("Vulkan"):
                    args.extend(["--device", device_id])
                    print(f"使用显卡：{line.strip()}", flush=True)
                    break
    try:
        return subprocess.call(args, cwd=servers[0].parent)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
