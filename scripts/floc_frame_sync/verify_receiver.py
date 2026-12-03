"""Verify received floc images, metadata and hashes without changing any files."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                return digest.hexdigest()
            digest.update(chunk)


def safe_path(root: Path, relative: str) -> Path:
    target = (root / relative).resolve()
    if os.path.commonpath((str(root.resolve()), str(target))) != str(root.resolve()):
        raise ValueError("记录包含越界路径：%s" % relative)
    return target


def verify(root: Path) -> dict:
    root = root.resolve()
    database = root / "receiver.sqlite3"
    errors = []
    if not database.is_file():
        return {"ok": False, "frames": 0, "errors": ["缺少 receiver.sqlite3，请先运行接收服务"]}
    db = sqlite3.connect(str(database))
    db.row_factory = sqlite3.Row
    try:
        rows = db.execute("SELECT * FROM frames ORDER BY captured_at,upload_id").fetchall()
    except sqlite3.DatabaseError as exc:
        return {"ok": False, "frames": 0, "errors": ["接收数据库无法读取：%s" % exc]}
    finally:
        db.close()

    seen_times = Counter()
    registered = set()
    sources = Counter()
    for row in rows:
        prefix = row["upload_id"][:8]
        try:
            image = safe_path(root, row["file"])
            registered.add(image)
            metadata_file = image.with_suffix(".json")
            if not image.is_file() or image.stat().st_size <= 4:
                raise ValueError("图片缺失或为空")
            with image.open("rb") as handle:
                if handle.read(2) != b"\xff\xd8":
                    raise ValueError("不是完整 JPEG 文件")
                handle.seek(-2, 2)
                if handle.read(2) != b"\xff\xd9":
                    raise ValueError("JPEG 结尾不完整")
            if sha256(image) != row["sha256"]:
                raise ValueError("图片 SHA-256 与数据库不一致")
            if not metadata_file.is_file():
                raise ValueError("缺少同名 JSON 元数据")
            metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
            if metadata.get("upload_id") != row["upload_id"] or metadata.get("sha256") != row["sha256"]:
                raise ValueError("JSON 与数据库标识不一致")
            if metadata.get("time_source") != "filename_start_plus_normalized_video_pts":
                raise ValueError("时间来源不是文件名开始时间加实际 PTS")
            if metadata.get("watermark_added") is not False:
                raise ValueError("图片被标记为新增过水印")
            if metadata.get("original_pixels_preserved") is not True:
                raise ValueError("图片未标记为原始像素保留")
            captured = datetime.fromisoformat(metadata["captured_at"])
            if captured.tzinfo is None:
                raise ValueError("拍摄时间缺少时区")
            expected = "CAM01_%s_%03d_%s.jpg" % (
                captured.strftime("%Y%m%d_%H%M%S"), captured.microsecond // 1000, prefix
            )
            if image.name != expected:
                raise ValueError("文件名时间与 JSON 拍摄时间不一致")
            source_key = (metadata.get("source_video"), metadata["captured_at"])
            seen_times[source_key] += 1
            sources[str(metadata.get("source_video"))] += 1
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
            errors.append("%s：%s" % (row["file"], exc))

    for (source, captured), count in seen_times.items():
        if count > 1:
            errors.append("%s 在 %s 有 %d 张重复时间图片" % (source, captured, count))
    disk_images = {path.resolve() for path in (root / "images").glob("*/*.jpg")} if (root / "images").exists() else set()
    for orphan in sorted(disk_images - registered):
        errors.append("存在未登记图片：%s" % orphan.relative_to(root))
    if not rows:
        errors.append("尚未收到任何图片")
    return {
        "ok": not errors,
        "frames": len(rows),
        "source_videos": len(sources),
        "per_video": dict(sorted(sources.items())),
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8-sig"))
        if set(config) != {"save_dir"}:
            raise ValueError("server_config.json 只能包含 save_dir")
        root = Path(str(config["save_dir"]).strip())
        if not root.is_absolute():
            root = args.config.resolve().parent / root
        report = verify(root)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print("\n[通过] 图片链路验收通过" if report["ok"] else "\n[失败] 请根据 errors 检查文件")
        return 0 if report["ok"] else 1
    except Exception as exc:
        print("[错误] %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
