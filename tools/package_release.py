"""Build reproducible-content source/offline ZIPs without workspace user data.

Run only after the model and portable runtimes have been prepared. All inputs
remain in place; output ZIPs are verified before their final names are assigned.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
VERSION = "0.1.2"
BASE = f"同据-v{VERSION}"
MODEL_NAME = "Spark-X2.5-4B-Q4_K_M.gguf"
MODEL_SIZE = 2600224352
MODEL_SHA256 = "adfcfa19a4ed6a5985da8bf565fe15f8e1a7e131d79bae2d19d48d1c40109428"
SOURCE_DIRS = ("tongju", "web", "docs", "examples", "tests", "tools", "design-specs")
SOURCE_FILES = ("start.py", "启动同据.cmd", "准备本地模型.cmd", "启动本地模型.cmd",
                "README.md", "THIRD_PARTY_NOTICES.md", "requirements.txt", ".gitignore",
                "DESIGN.md", ".impeccable/design.json")
EXCLUDED_PARTS = {"__pycache__", ".git", ".playwright-cli", "download-chunks", "downloads",
                  "data", "output", "dist", ".pytest_cache", "node_modules"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def eligible(path: Path) -> bool:
    relative = path.relative_to(ROOT)
    return (path.is_file() and not path.is_symlink()
            and not any(part in EXCLUDED_PARTS for part in relative.parts)
            and not path.name.endswith((".part", ".pyc", ".pyo", ".log", ".tmp")))


def source_files() -> list[Path]:
    files = [ROOT / name for name in SOURCE_FILES]
    for directory in SOURCE_DIRS:
        files.extend(path for path in (ROOT / directory).rglob("*") if eligible(path))
    missing = [str(path.relative_to(ROOT)) for path in files if not path.is_file()]
    if missing:
        raise RuntimeError(f"Missing release files: {missing}")
    return sorted(set(files), key=lambda path: path.relative_to(ROOT).as_posix())


def offline_files() -> list[Path]:
    receipt_path = ROOT / "runtime" / "verified-artifacts.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt.get("backend") != "vulkan":
        raise RuntimeError("This offline release expects the verified Vulkan runtime")
    model = ROOT / "models" / MODEL_NAME
    if model.stat().st_size != MODEL_SIZE or sha256(model) != MODEL_SHA256:
        raise RuntimeError("Model size or SHA-256 does not match the pinned release")
    required = [ROOT / "python" / "python.exe", ROOT / "python" / "source-receipt.json",
                ROOT / "runtime" / "vulkan" / "llama-server.exe",
                ROOT / "runtime" / "vulkan" / "LICENSE-LLAMA.txt",
                ROOT / "models" / "LICENSE-APACHE-2.0.txt"]
    for path in required:
        if not path.is_file():
            raise RuntimeError(f"Missing offline component: {path.relative_to(ROOT)}")
    files = source_files() + [model, receipt_path, required[-1]]
    for directory in (ROOT / "python", ROOT / "runtime" / "vulkan"):
        files.extend(path for path in directory.rglob("*") if eligible(path))
    return sorted(set(files), key=lambda path: path.relative_to(ROOT).as_posix())


def build(kind: str) -> dict:
    files = source_files() if kind == "source" else offline_files()
    label = "源码" if kind == "source" else "离线完整版"
    target = DIST / f"{BASE}-{label}.zip"
    staging = target.with_suffix(".zip.part")
    DIST.mkdir(exist_ok=True)
    members = []
    print(f"BUILD {target.name}: {len(files)} files", flush=True)
    with zipfile.ZipFile(staging, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6, allowZip64=True) as archive:
        for path in files:
            relative = path.relative_to(ROOT).as_posix()
            archive_name = f"{BASE}/{relative}"
            compression = zipfile.ZIP_STORED if path.suffix == ".gguf" else zipfile.ZIP_DEFLATED
            archive.write(path, archive_name, compress_type=compression)
            entry = archive.getinfo(archive_name)
            members.append({"path": relative, "size": entry.file_size,
                            "crc32": f"{entry.CRC:08x}", "compression": entry.compress_type})
    with zipfile.ZipFile(staging) as archive:
        bad_member = archive.testzip()
        if bad_member:
            raise RuntimeError(f"ZIP CRC verification failed: {bad_member}")
        if len(archive.infolist()) != len(files):
            raise RuntimeError("ZIP member count mismatch")
    digest = sha256(staging)
    size = staging.stat().st_size
    os.replace(staging, target)
    receipt = {"version": VERSION, "kind": kind, "archive": target.name,
               "created_local": time.strftime("%Y-%m-%d %H:%M:%S"),
               "size_bytes": size, "sha256": digest, "zip_crc": "PASS",
               "file_count": len(members), "members": members,
               "excluded": ["workspace data", "logs", "download caches", "partial downloads", "browser artifacts"]}
    receipt_path = target.with_suffix(".receipt.json")
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    target.with_suffix(".sha256").write_text(f"{digest}  {target.name}\n", encoding="utf-8")
    print(f"VERIFIED {target.name}: {size} bytes, SHA256={digest}, ZIP CRC=PASS", flush=True)
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=("source", "offline", "all"), default="all")
    args = parser.parse_args()
    kinds = ("source", "offline") if args.kind == "all" else (args.kind,)
    for kind in kinds:
        build(kind)


if __name__ == "__main__":
    main()
