"""Create a clean integration ZIP; never copy raw data, environments or runtime DBs.

Run with backend/.venv/bin/python scripts/build_handoff.py.
The generated manifest and OpenAPI describe this exact source/model snapshot.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import io
import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

ROOT = Path(__file__).resolve().parents[1]
TASKS = {"turbidity_prediction", "dosage_forward", "floc_assessment", "multimodal"}
PACKAGES = ("fastapi", "uvicorn", "pydantic", "pydantic-settings", "python-multipart",
            "pandas", "numpy", "scipy", "scikit-learn", "lightgbm", "catboost", "xgboost",
            "joblib", "pillow", "openpyxl", "httpx", "pytest")
SKIP = {"__pycache__", ".pytest_cache", "node_modules", ".git", ".venv", "dist", "vendor",
        "client_data", "exports", "output", "logs", "storage"}
CLIENT_CONFIG = {"video_dir": "D:/FlocVideos", "server_url": "http://127.0.0.1:8765"}


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def select_models(models_dir):
    active = json.loads((models_dir / "active.json").read_text(encoding="utf-8"))
    if set(active) != TASKS:
        raise ValueError("Expected all four active model tasks")
    records = json.loads((models_dir / "experiments.json").read_text(encoding="utf-8"))
    by_id = {r["experiment_id"]: r for r in records}
    selected = set()
    pending = list(active.values())
    while pending:
        key = pending.pop()
        if key in selected:
            continue
        if not re.fullmatch(r"exp-[a-f0-9]{10}", key) or key not in by_id:
            raise ValueError("Invalid/missing model record: " + key)
        if not (models_dir / (key + ".joblib")).is_file():
            raise ValueError("Missing model artifact: " + key)
        selected.add(key)
        auxiliary = by_id[key].get("auxiliary_experiment_id")
        if auxiliary:
            pending.append(auxiliary)
    # Metrics/config are retained; historical point-by-point scatter samples are not.
    exported = [{**r, "scatter": []} for r in records if r["experiment_id"] in selected]
    return active, exported


def source_files(root):
    # Allowlist trees and suffixes, not a recursive ZIP of the workspace.
    trees = {
        "backend/app": {".py"}, "backend/scripts": {".py"},
        "frontend/src": {".ts", ".vue", ".css", ".scss", ".svg", ".png", ".jpg"},
        "frontend/public": {".svg", ".png", ".ico"},
        "docs": {".md", ".json"},
        "scripts": {".py", ".md", ".bat", ".sh", ".json", ".example"},
    }
    for tree, suffixes in trees.items():
        folder = root / tree
        if not folder.exists():
            continue
        for path in sorted(folder.rglob("*")):
            relative = path.relative_to(root)
            if path.is_file() and not path.is_symlink() and not (set(relative.parts) & SKIP):
                if path.suffix in suffixes and path.name != ".env":
                    yield relative.as_posix(), path
    for name in ("README.md", "start_all.sh", ".env.example", "backend/requirements.txt",
                 "frontend/package.json", "frontend/package-lock.json", "frontend/index.html",
                 "frontend/tsconfig.json", "frontend/tsconfig.app.json", "frontend/tsconfig.node.json",
                 "frontend/vite.config.ts", "frontend/.env.example"):
        if (root / name).is_file():
            yield name, root / name


def build(output):
    # Fresh schema export belongs to this source version, not an old deployment.
    subprocess.run([sys.executable, str(ROOT / "backend/scripts/export_integration_contract.py")], check=True)
    active, records = select_models(ROOT / "backend/storage/models")
    versions = {p: importlib.metadata.version(p) for p in PACKAGES}
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output.mkdir(parents=True, exist_ok=True)
    prefix = "water_quality_phase2"
    target = output / ("water_quality_phase2_handoff_" + timestamp + ".zip")
    manifest = {"created_at": datetime.now(timezone.utc).isoformat(),
                "python": sys.version.split()[0], "active_models": active,
                "included_models": [{k: r.get(k) for k in ("experiment_id", "name", "algorithm", "features", "auxiliary_experiment_id")} for r in records],
                "dependency_versions": versions, "files": {}}
    with ZipFile(target, "x", ZIP_DEFLATED, allowZip64=True) as archive:
        def add(name, content):
            if name in manifest["files"]:
                raise ValueError("Duplicate archive entry: " + name)
            manifest["files"][name] = {"bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
            archive.writestr(prefix + "/" + name, content,
                             compress_type=ZIP_STORED if name.endswith(".zip") else ZIP_DEFLATED)

        for name, source in source_files(ROOT):
            content = json_bytes(CLIENT_CONFIG) if name == "scripts/floc_frame_sync/client_config.json" else source.read_bytes()
            add(name, content)
        add("START_HERE.md", (ROOT / "docs/integration/HANDOFF.md").read_bytes())
        add("backend/requirements-integration.txt", ("# Tested direct dependencies; Python 3.12 x64. No torch/CUDA needed for shipped models.\n" +
            "".join(f"{p}=={v}\n" for p, v in versions.items())).encode())
        add("backend/.env", (ROOT / "scripts/delivery/backend.env.example").read_bytes())
        add("backend/storage/models/active.json", json_bytes(active))
        add("backend/storage/models/experiments.json", json_bytes(records))
        for record in records:
            name = record["experiment_id"] + ".joblib"
            add("backend/storage/models/" + name, (ROOT / "backend/storage/models" / name).read_bytes())
        for name in ("floc_frame_client_win7_complete.zip", "floc_frame_receiver_win10_complete.zip"):
            source = ROOT / "scripts/floc_frame_sync/dist" / name
            with ZipFile(source) as component:
                if component.testzip():
                    raise ValueError("Corrupt frame bundle: " + name)
                # Refuse stale source hidden inside an otherwise valid ZIP.
                for item in component.namelist():
                    leaf = Path(item).name
                    if leaf.endswith((".py", ".bat", ".json", ".md")) and "/runtime/" not in item:
                        original = ROOT / "scripts/floc_frame_sync" / leaf
                        if leaf == "plant_frame_extractor.py":
                            original = ROOT / "scripts" / leaf
                        if original.exists() and component.read(item) != original.read_bytes():
                            raise ValueError("Stale frame bundle, rebuild first: " + item)
            # Release config must not point at the developer's internal machine.
            buffer = io.BytesIO()
            with ZipFile(source) as component, ZipFile(buffer, "w", ZIP_DEFLATED) as sanitized:
                for item in component.infolist():
                    content = json_bytes(CLIENT_CONFIG) if item.filename.endswith("/client_config.json") else component.read(item)
                    sanitized.writestr(item, content)
            add("frame_tools/" + name, buffer.getvalue())
        add("frame_tools/交付说明.md", (ROOT / "scripts/floc_frame_sync/DELIVERY_README.md").read_bytes())
        archive.writestr(prefix + "/MANIFEST.json", json_bytes(manifest))
    with ZipFile(target) as archive:
        if archive.testzip():
            raise ValueError("Archive CRC verification failed")
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".zip.sha256").write_text(digest + "  " + target.name + "\n", encoding="ascii")
    print(json.dumps({"zip": str(target), "bytes": target.stat().st_size, "files": len(manifest["files"]),
                      "models": len(records), "sha256": digest}, ensure_ascii=False))
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    build(parser.parse_args().output.resolve())
