"""Validated import of offline floc-frame bundles into the existing image centre."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import threading
from typing import Any
from zipfile import BadZipFile, ZipFile

from app.services import frame_quality, video_service


BUNDLE_FORMAT = "floc-offline-bundle"
BUNDLE_VERSION = 1
MAX_ENTRIES = 100_000
MAX_MANIFEST_BYTES = 50 * 1024 * 1024
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_METADATA_BYTES = 1024 * 1024
IMPORT_LOG = video_service.FRAMES_DIR / ".offline_imports.json"
_LOCK = threading.Lock()


def _safe_name(name: str) -> str:
    path = PurePosixPath(name)
    if path.is_absolute() or not path.parts or ".." in path.parts or "" in path.parts:
        raise ValueError("数据包包含非法路径")
    return str(path)


def _sha256_stream(handle) -> tuple[str, int, bytes, bytes]:
    digest = hashlib.sha256()
    size = 0
    first = b""
    last = b""
    while True:
        chunk = handle.read(1024 * 1024)
        if not chunk:
            break
        if not first:
            first = chunk[:2]
        last = (last + chunk)[-2:]
        size += len(chunk)
        if size > MAX_IMAGE_BYTES:
            raise ValueError("数据包中存在超过20 MB的图片")
        digest.update(chunk)
    return digest.hexdigest(), size, first, last


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                return digest.hexdigest()
            digest.update(chunk)


def validate_bundle(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not path.is_file() or path.suffix.lower() != ".zip":
        raise ValueError("请选择现场导出的ZIP数据包")
    try:
        with ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ENTRIES:
                raise ValueError("数据包文件数量异常")
            names = [_safe_name(info.filename) for info in infos if not info.is_dir()]
            if len(names) != len(set(names)):
                raise ValueError("数据包包含重复文件名")
            if "manifest.json" not in names:
                raise ValueError("数据包缺少 manifest.json")
            manifest_info = archive.getinfo("manifest.json")
            if manifest_info.file_size > MAX_MANIFEST_BYTES:
                raise ValueError("manifest.json 过大")
            manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
            if manifest.get("format") != BUNDLE_FORMAT or manifest.get("version") != BUNDLE_VERSION:
                raise ValueError("不支持的数据包格式或版本")
            frames = manifest.get("frames")
            if not isinstance(frames, list) or manifest.get("frame_count") != len(frames):
                raise ValueError("数据包帧数量不一致")
            available = set(names)
            validated = []
            upload_ids = set()
            for item in frames:
                upload_id = str(item.get("upload_id", ""))
                if not re.fullmatch(r"[a-f0-9]{32}", upload_id) or upload_id in upload_ids:
                    raise ValueError("数据包包含非法或重复 upload_id")
                upload_ids.add(upload_id)
                image_name = _safe_name(str(item.get("image", "")))
                metadata_name = _safe_name(str(item.get("metadata", "")))
                if image_name not in available or metadata_name not in available:
                    raise ValueError("数据包清单引用的图片或JSON不存在")
                if archive.getinfo(metadata_name).file_size > MAX_METADATA_BYTES:
                    raise ValueError("单个图片JSON元数据过大")
                sidecar = json.loads(archive.read(metadata_name).decode("utf-8"))
                record = item.get("record")
                if sidecar != record or not isinstance(record, dict):
                    raise ValueError("清单与同名JSON元数据不一致")
                if record.get("upload_id") != upload_id or record.get("sha256") != item.get("sha256"):
                    raise ValueError("图片标识或摘要在清单中不一致")
                if record.get("time_source") != "filename_start_plus_normalized_video_pts":
                    raise ValueError("图片时间来源不符合文件名加实际PTS规则")
                if record.get("watermark_added") is not False or record.get("original_pixels_preserved") is not True:
                    raise ValueError("数据包不是未新增水印的原始抽帧")
                captured = datetime.fromisoformat(str(record["captured_at"]))
                if captured.tzinfo is None:
                    raise ValueError("图片时间缺少时区")
                if Path(str(record.get("source_video", ""))).name != record.get("source_video"):
                    raise ValueError("源视频名称非法")
                with archive.open(image_name) as handle:
                    digest, size, first, last = _sha256_stream(handle)
                if digest != item.get("sha256") or first != b"\xff\xd8" or last != b"\xff\xd9":
                    raise ValueError("图片摘要不一致或JPEG不完整")
                validated.append({**item, "record": record, "image_size": size})
            return manifest, validated
    except (BadZipFile, KeyError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("离线数据包损坏或结构错误") from exc


def _video_id(record: dict[str, Any]) -> str:
    source_key = "%s|%s|%s" % (
        record.get("camera_id", "CAM01"), record.get("source_video", ""), record.get("video_id", "")
    )
    return "vid-field-" + hashlib.sha256(source_key.encode("utf-8")).hexdigest()[:12]


def _write_image(archive: ZipFile, archive_name: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")
    try:
        with archive.open(archive_name) as source, temporary.open("wb") as output:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def import_bundle(path: Path) -> dict[str, Any]:
    checksum_path = path.with_suffix(path.suffix + ".sha256")
    if not checksum_path.is_file():
        raise ValueError("缺少同名 .sha256 校验文件，请将现场生成的两个文件一起复制")
    parts = checksum_path.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or not re.fullmatch(r"[a-f0-9]{64}", parts[0]):
        raise ValueError(".sha256 校验文件格式错误")
    bundle_sha256 = _file_sha256(path)
    if bundle_sha256 != parts[0]:
        raise ValueError("ZIP数据包SHA-256不一致，复制过程可能损坏")
    manifest, records = validate_bundle(path)
    imported = skipped = repaired = 0
    affected: set[str] = set()
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    with _LOCK, ZipFile(path) as archive:
        registry = video_service._load_registry()
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in records:
            grouped[_video_id(item["record"])].append(item)

        for video_id, items in grouped.items():
            directory = video_service.FRAMES_DIR / video_id
            directory.mkdir(parents=True, exist_ok=True)
            frames_path = directory / "frames.json"
            frames = json.loads(frames_path.read_text()) if frames_path.exists() else []
            existing = {frame.get("upload_id"): frame for frame in frames if frame.get("upload_id")}
            first_record = items[0]["record"]
            bundle_ids = set(registry.get(video_id, {}).get("offline_bundle_ids", []))
            bundle_ids.add(manifest["bundle_id"])

            for item in sorted(items, key=lambda value: value["record"]["captured_at"]):
                record = item["record"]
                upload_id = item["upload_id"]
                filename = "field_%s.jpg" % upload_id
                target = directory / filename
                prior = existing.get(upload_id)
                if prior is not None and target.is_file() and _file_sha256(target) == item["sha256"]:
                    skipped += 1
                    continue
                _write_image(archive, item["image"], target)
                quality = frame_quality.assess_frame(target)
                frame = {
                    "image_id": "field-%s" % upload_id,
                    "image_time": record["captured_at"],
                    "target_time": record.get("target_time") or (
                        datetime.fromisoformat(record["captured_at"]) + timedelta(minutes=24)
                    ).isoformat(timespec="milliseconds"),
                    "water_time": record.get("water_time"),
                    "file_name": filename,
                    "video_id": video_id,
                    "camera_id": record.get("camera_id", "CAM01"),
                    "upload_id": upload_id,
                    "sha256": item["sha256"],
                    "source_video": record["source_video"],
                    "actual_offset_seconds": record.get("actual_offset_seconds"),
                    "time_source": record["time_source"],
                    "processing_version": record.get("processing_version", "field_v2"),
                    "watermark_added": False,
                    "original_pixels_preserved": True,
                    "offline_bundle_id": manifest["bundle_id"],
                    **quality,
                }
                if prior is None:
                    frames.append(frame)
                    imported += 1
                else:
                    frames[frames.index(prior)] = frame
                    repaired += 1
                existing[upload_id] = frame
                affected.add(video_id)

            frames.sort(key=lambda frame: frame["image_time"])
            frames_path.write_text(json.dumps(frames, ensure_ascii=False, indent=2))
            starts = [
                datetime.fromisoformat(item["record"]["captured_at"])
                - timedelta(seconds=float(item["record"].get("actual_offset_seconds", 0)))
                for item in items
            ]
            offsets = [float(item["record"].get("actual_offset_seconds", 0)) for item in items]
            registry[video_id] = {
                **registry.get(video_id, {}),
                "video_id": video_id,
                "name": first_record["source_video"],
                "path": "",
                "source": "offline_frame_bundle",
                "size_bytes": sum(
                    (directory / frame["file_name"]).stat().st_size
                    for frame in frames if (directory / frame["file_name"]).is_file()
                ),
                "uploaded_at": registry.get(video_id, {}).get("uploaded_at", now),
                "guessed_start_time": min(starts).isoformat(timespec="milliseconds"),
                "frame_count": len(frames),
                "start_time": min(starts).isoformat(timespec="milliseconds"),
                "interval_seconds": 300.0,
                "camera_id": first_record.get("camera_id", "CAM01"),
                "duration_seconds": max(offsets) if offsets else 0.0,
                "width": None,
                "height": None,
                "fps": 0.0,
                "screened_at": now,
                "passed_count": sum(1 for frame in frames if frame.get("quality_passed")),
                "original_video_available": False,
                "offline_bundle_ids": sorted(bundle_ids),
            }
        video_service._save_registry(registry)

    log = []
    if IMPORT_LOG.exists():
        try:
            log = json.loads(IMPORT_LOG.read_text())
        except (OSError, json.JSONDecodeError):
            log = []
    summary = {
        "bundle_id": manifest["bundle_id"],
        "bundle_sha256": bundle_sha256,
        "bundle_file": str(path.resolve()),
        "imported_at": now,
        "bundle_frames": len(records),
        "imported": imported,
        "skipped_duplicates": skipped,
        "repaired": repaired,
        "affected_videos": sorted(affected),
    }
    log.append(summary)
    IMPORT_LOG.parent.mkdir(parents=True, exist_ok=True)
    IMPORT_LOG.write_text(json.dumps(log, ensure_ascii=False, indent=2))
    return summary
