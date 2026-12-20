"""Download pinned public artifacts into this project, verify, then extract.

No system-wide installation. Downloads only run when this script is invoked.
"""
from __future__ import annotations

import concurrent.futures
import argparse
import hashlib
import json
import os
import time
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "runtime" / "downloads"
MODEL = {
    "name": "Spark-X2.5-4B-Q4_K_M.gguf",
    "size": 2600224352,
    "sha256": "adfcfa19a4ed6a5985da8bf565fe15f8e1a7e131d79bae2d19d48d1c40109428",
    "url": "https://huggingface.co/XHToken/Spark-X2.5-4B-GGUF/resolve/9826e0be84e6e6e8b9668abc91421109a1df1e2d/Spark-X2.5-4B-Q4_K_M.gguf",
}
RELEASE = "b11960"


def prepare_licenses(backend):
    licenses = [
        (f"https://raw.githubusercontent.com/ggml-org/llama.cpp/{RELEASE}/LICENSE",
         ROOT / "runtime" / backend / "LICENSE-LLAMA.txt", 1078,
         "94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d"),
        ("https://www.apache.org/licenses/LICENSE-2.0.txt",
         ROOT / "models" / "LICENSE-APACHE-2.0.txt", 11358,
         "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"),
    ]
    for url, path, size, digest in licenses:
        download(url, path, size, digest)


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def get_json(url):
    with urlopen(Request(url, headers={"User-Agent": "Tongju-Setup/0.1"}), timeout=30) as response:
        return json.load(response)


def download(url, target, size, digest=None):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size == size:
        actual = sha256(target)
        if not digest or actual == digest:
            print(f"READY {target.name} SHA256={actual}", flush=True)
            return actual
    partial = target.with_suffix(target.suffix + ".part")
    for attempt in range(5):
        offset = partial.stat().st_size if partial.exists() else 0
        if offset > size:
            raise RuntimeError(f"Partial file too large: {partial}")
        if offset == size:
            break
        headers = {"User-Agent": "Tongju-Setup/0.1"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        try:
            with urlopen(Request(url, headers=headers), timeout=45) as response:
                if offset and response.status != 206:
                    # Restart rather than append an ignored range.
                    offset = 0
                if response.status == 206 and not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                    raise RuntimeError("Unexpected byte range")
                with partial.open("ab" if offset else "wb") as f:
                    last = time.monotonic()
                    while block := response.read(2 * 1024 * 1024):
                        f.write(block)
                        offset += len(block)
                        if offset > size:
                            raise RuntimeError("Unexpected download length")
                        if time.monotonic() - last > 8:
                            print(f"DOWNLOAD {target.name}: {offset/size:.1%} ({offset//1048576} MiB)", flush=True)
                            last = time.monotonic()
            if partial.stat().st_size == size:
                break
        except Exception as exc:
            print(f"RETRY {target.name} #{attempt+1}: {type(exc).__name__}: {exc}", flush=True)
            if attempt == 4:
                raise
    if not partial.exists() or partial.stat().st_size != size:
        raise RuntimeError("Incomplete download")
    actual = sha256(partial)
    if digest and actual != digest:
        raise RuntimeError(f"SHA256 mismatch for {target.name}: {actual}")
    os.replace(partial, target)
    print(f"VERIFIED {target.name} SHA256={actual}", flush=True)
    return actual


def download_model():
    target = ROOT / "models" / MODEL["name"]
    if target.exists():
        return download(MODEL["url"], target, MODEL["size"], MODEL["sha256"])
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    prefix = partial.stat().st_size if partial.exists() else 0
    if prefix > MODEL["size"]:
        raise RuntimeError("Model staging file exceeds expected size")
    chunks = target.parent / "download-chunks"
    chunks.mkdir(exist_ok=True)
    spans = [(start, min(start + 32 * 1024 * 1024, MODEL["size"]) - 1)
             for start in range(prefix, MODEL["size"], 32 * 1024 * 1024)]

    def fetch_span(span):
        start, end = span
        path = chunks / f"{start}-{end}.part"
        expected = end - start + 1
        if path.exists() and path.stat().st_size == expected:
            return path
        for attempt in range(4):
            try:
                received = path.stat().st_size if path.exists() else 0
                if received > expected:
                    raise RuntimeError("Staged range is too large")
                if received == expected:
                    return path
                resume = start + received
                req = Request(MODEL["url"] + f"?download=true&segment={start}&resume={received}&attempt={attempt}",
                              headers={"User-Agent": "Tongju-Setup/0.1", "Range": f"bytes={resume}-{end}"})
                with urlopen(req, timeout=45) as response:
                    content_range = response.headers.get("Content-Range", "")
                    if response.status != 206 or content_range != f"bytes {resume}-{end}/{MODEL['size']}":
                        raise RuntimeError(f"Range not honored: {response.status} {content_range}")
                    request_started = time.monotonic()
                    with path.open("ab") as f:
                        while block := response.read1(min(256 * 1024, expected - received + 1)):
                            received += len(block)
                            if received > expected:
                                raise RuntimeError("Range response too long")
                            f.write(block)
                            if time.monotonic() - request_started > 180:
                                raise TimeoutError("Range transfer exceeded three minutes; resuming")
                    if received != expected:
                        raise RuntimeError("Range response truncated")
                print(f"MODEL SEGMENT {start//1048576}-{end//1048576} MiB ready", flush=True)
                return path
            except Exception as exc:
                print(f"SEGMENT RETRY {start} #{attempt+1}: {type(exc).__name__}", flush=True)
                if attempt == 3:
                    raise

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        paths = list(pool.map(fetch_span, spans))
    with partial.open("ab") as combined:
        for path in paths:
            with path.open("rb") as source:
                for block in iter(lambda: source.read(8 * 1024 * 1024), b""):
                    combined.write(block)
    if partial.stat().st_size != MODEL["size"]:
        raise RuntimeError("Combined model has wrong size")
    actual = sha256(partial)
    if actual != MODEL["sha256"]:
        raise RuntimeError(f"Model hash mismatch: {actual}")
    os.replace(partial, target)
    for path in paths:
        path.unlink()
    print(f"VERIFIED {target.name} SHA256={actual}", flush=True)
    return actual


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=["vulkan", "cuda"], default="vulkan")
    args = parser.parse_args()
    release = get_json(f"https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/{RELEASE}")
    wanted = ([f"llama-{RELEASE}-bin-win-vulkan-x64.zip"] if args.backend == "vulkan" else
              [f"llama-{RELEASE}-bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-12.4-x64.zip"])
    assets = {a["name"]: a for a in release["assets"]}
    records = []

    def get_runtime(name):
        a = assets[name]
        expected = a.get("digest", "")
        expected = expected.removeprefix("sha256:") if expected else None
        path = CACHE / name
        actual = download(a["browser_download_url"], path, a["size"], expected)
        destination = ROOT / "runtime" / args.backend
        destination.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
            if bad:
                raise RuntimeError(f"ZIP CRC failed: {bad}")
            for member in z.infolist():
                resolved = (destination / member.filename).resolve()
                if not resolved.is_relative_to(destination.resolve()):
                    raise RuntimeError("Unsafe archive path")
            z.extractall(destination)
        return {"name": name, "url": a["browser_download_url"], "size": a["size"], "sha256": actual, "upstream_digest": expected}

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        future_model = pool.submit(download_model)
        futures = [pool.submit(get_runtime, name) for name in wanted]
        for future in futures:
            records.append(future.result())
        future_model.result()
    prepare_licenses(args.backend)
    records.append(MODEL)
    (ROOT / "runtime" / "verified-artifacts.json").write_text(json.dumps({"release": RELEASE, "backend": args.backend, "artifacts": records}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("SETUP COMPLETE", flush=True)


if __name__ == "__main__":
    main()
