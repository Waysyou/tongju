"""Prepare the official Windows embeddable Python for a portable workbench."""
from __future__ import annotations

import base64
import json
import time
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

from setup_spark import ROOT, CACHE, download, sha256

URL = "https://www.python.org/ftp/python/3.13.5/python-3.13.5-embed-amd64.zip"


def main():
    for attempt in range(4):
        try:
            with urlopen(Request(URL, method="HEAD", headers={"User-Agent": "Tongju-Setup/0.1"}), timeout=20) as response:
                size = int(response.headers["Content-Length"])
            break
        except OSError:
            if attempt == 3:
                raise
            time.sleep(1)
    expected = None
    try:
        with urlopen(URL + ".sigstore", timeout=20) as response:
            sig = json.load(response)
            expected = base64.b64decode(sig["messageSignature"]["messageDigest"]["digest"]).hex()
    except (OSError, ValueError, KeyError):
        pass
    target = CACHE / "python-3.13.5-embed-amd64.zip"
    digest = download(URL, target, size, expected)
    destination = ROOT / "python"
    destination.mkdir(exist_ok=True)
    with zipfile.ZipFile(target) as z:
        if z.testzip():
            raise RuntimeError("Python ZIP failed CRC verification")
        for member in z.infolist():
            if not (destination / member.filename).resolve().is_relative_to(destination.resolve()):
                raise RuntimeError("Unsafe archive path")
        z.extractall(destination)
    (destination / "python313._pth").write_text("python313.zip\n.\n..\n", encoding="utf-8")
    (destination / "source-receipt.json").write_text(json.dumps({"url": URL, "size": size, "sha256": digest,
                                                              "upstream_digest": expected}, indent=2), encoding="utf-8")
    print("PORTABLE PYTHON READY", flush=True)


if __name__ == "__main__":
    main()
