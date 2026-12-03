"""Verify packaged files without importing the app or loading pickle models."""
import hashlib
import json
from pathlib import Path


def verify(root):
    root = root.resolve()
    manifest = json.loads((root / "MANIFEST.json").read_text(encoding="utf-8"))
    for name, expected in manifest["files"].items():
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise RuntimeError("Missing or unsafe path: " + name)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != expected["sha256"] or path.stat().st_size != expected["bytes"]:
            raise RuntimeError("File changed: " + name)
    print("Verified %d packaged files" % len(manifest["files"]))


if __name__ == "__main__":
    verify(Path(__file__).resolve().parents[2])
