"""Create an incremental offline transfer bundle from received floc frames."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import uuid
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile


BEIJING = timezone(timedelta(hours=8))
BUNDLE_FORMAT = "floc-offline-bundle"
BUNDLE_VERSION = 1


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                return digest.hexdigest()
            digest.update(chunk)


def connect(root: Path) -> sqlite3.Connection:
    database = root / "receiver.sqlite3"
    if not database.is_file():
        raise ValueError("缺少 receiver.sqlite3，请先运行照片接收服务")
    db = sqlite3.connect(str(database), timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("""
        CREATE TABLE IF NOT EXISTS exported_frames(
          upload_id TEXT PRIMARY KEY, bundle_id TEXT NOT NULL, exported_at TEXT NOT NULL
        )
    """)
    db.commit()
    return db


def export_bundle(root: Path, *, include_exported: bool = False) -> dict:
    root = root.resolve()
    output_dir = root / "exports"
    output_dir.mkdir(parents=True, exist_ok=True)
    db = connect(root)
    try:
        where = "" if include_exported else "WHERE e.upload_id IS NULL"
        rows = db.execute("""
            SELECT f.* FROM frames f LEFT JOIN exported_frames e ON e.upload_id=f.upload_id
            %s ORDER BY f.captured_at,f.upload_id
        """ % where).fetchall()
        if not rows:
            return {"status": "empty", "frame_count": 0, "message": "没有尚未导出的图片"}

        now = datetime.now(BEIJING)
        bundle_id = "%s-%s" % (now.strftime("%Y%m%dT%H%M%S"), uuid.uuid4().hex[:8])
        filename = "floc_bundle_%s.zip" % bundle_id
        target = output_dir / filename
        temporary = target.with_suffix(".zip.part")
        records = []
        try:
            with ZipFile(str(temporary), "w", allowZip64=True) as archive:
                for row in rows:
                    image = (root / row["file"]).resolve()
                    metadata_file = image.with_suffix(".json")
                    if not image.is_file() or not metadata_file.is_file():
                        raise ValueError("图片或JSON缺失：%s" % row["file"])
                    if file_sha256(image) != row["sha256"]:
                        raise ValueError("图片SHA-256不一致：%s" % row["file"])
                    metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
                    archive_image = "data/%s" % row["file"].replace("\\", "/")
                    archive_metadata = str(Path(archive_image).with_suffix(".json")).replace("\\", "/")
                    archive.write(str(image), archive_image, compress_type=ZIP_STORED)
                    archive.write(str(metadata_file), archive_metadata, compress_type=ZIP_DEFLATED)
                    records.append({
                        "upload_id": row["upload_id"],
                        "sha256": row["sha256"],
                        "image": archive_image,
                        "metadata": archive_metadata,
                        "captured_at": row["captured_at"],
                        "source_video": row["source_video"],
                        "record": metadata,
                    })
                manifest = {
                    "format": BUNDLE_FORMAT,
                    "version": BUNDLE_VERSION,
                    "bundle_id": bundle_id,
                    "exported_at": now.isoformat(timespec="milliseconds"),
                    "frame_count": len(records),
                    "frames": records,
                }
                archive.writestr(
                    "manifest.json",
                    json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
                    compress_type=ZIP_DEFLATED,
                )
            with ZipFile(str(temporary)) as archive:
                failed = archive.testzip()
                if failed:
                    raise ValueError("数据包内部文件校验失败：%s" % failed)
            os.replace(str(temporary), str(target))
            bundle_sha = file_sha256(target)
            checksum = target.with_suffix(target.suffix + ".sha256")
            checksum.write_text("%s  %s\n" % (bundle_sha, target.name), encoding="ascii")
            exported_at = now.isoformat(timespec="milliseconds")
            with db:
                db.executemany(
                    "INSERT OR REPLACE INTO exported_frames VALUES(?,?,?)",
                    [(row["upload_id"], bundle_id, exported_at) for row in rows],
                )
            return {
                "status": "created",
                "bundle_id": bundle_id,
                "frame_count": len(records),
                "file": str(target),
                "sha256_file": str(checksum),
                "sha256": bundle_sha,
            }
        finally:
            if temporary.exists():
                temporary.unlink()
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--all", action="store_true", help="恢复用：重新导出包括历史已导出图片")
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8-sig"))
        if set(config) != {"save_dir"}:
            raise ValueError("server_config.json 只能包含 save_dir")
        root = Path(str(config["save_dir"]).strip())
        if not root.is_absolute():
            root = args.config.resolve().parent / root
        report = export_bundle(root, include_exported=args.all)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if report["status"] == "empty":
            print("\n[完成] 没有新图片需要导出")
        else:
            print("\n[完成] 请把 ZIP 和同名 .sha256 文件一起复制回来")
        return 0
    except Exception as exc:
        print("[错误] %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
