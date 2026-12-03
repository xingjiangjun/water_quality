"""Windows 7 offline watcher: extract locally, upload only JPEG frames over LAN."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import shutil
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse


BEIJING = timezone(timedelta(hours=8))
SCAN_SECONDS = 10.0
STABLE_SECONDS = 60.0
RETRY_SECONDS = 60.0
SERVER_TIMEOUT_SECONDS = 120.0


def load_extractor():
    here = Path(__file__).resolve().parent
    candidates = [here / "plant_frame_extractor.py", here.parent / "plant_frame_extractor.py"]
    path = next((item for item in candidates if item.is_file()), None)
    if path is None:
        raise ValueError("缺少 plant_frame_extractor.py")
    spec = importlib.util.spec_from_file_location("plant_frame_extractor", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def executable(base: Path, name: str) -> str:
    candidates = [base / "bin" / (name + ".exe"), base.parent / "bin" / (name + ".exe")]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate.resolve())
    found = shutil.which(name)
    if found:
        return found
    raise ValueError("找不到 %s；请把 Windows 兼容版本放入 bin 目录" % name)


def load_config(path: Path, extractor) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if set(data) != {"video_dir", "server_url"}:
        raise ValueError("client_config.json 只能包含 video_dir 和 server_url")
    base = path.resolve().parent
    video_dir = Path(str(data["video_dir"]).strip())
    if not video_dir.is_absolute():
        video_dir = base / video_dir
    video_dir = video_dir.resolve()
    if not video_dir.is_dir():
        raise ValueError("视频目录不存在：%s" % video_dir)
    server_url = str(data["server_url"]).strip().rstrip("/")
    if "://" not in server_url:
        server_url = "http://" + server_url
    parsed = urlparse(server_url)
    if (parsed.scheme != "http" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("服务器地址应类似 http://10.113.244.10:8765")
    cache_dir = base / "client_data"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cfg = dict(extractor.DEFAULTS)
    cfg.update(
        video_dir=video_dir,
        output_dir=cache_dir,
        ffmpeg=executable(base, "ffmpeg"),
        ffprobe=executable(base, "ffprobe"),
        interval_seconds=300.0,
        tail_margin_seconds=2.0,
        poll_seconds=SCAN_SECONDS,
        stable_seconds=STABLE_SECONDS,
        timeout_seconds=120.0,
        retry_seconds=RETRY_SECONDS,
        camera_id="CAM01",
        time_offset_seconds=0.0,
        recursive=True,
        expected_duration_seconds=3600.0,
        duration_tolerance_seconds=120.0,
        min_free_gb=2.0,
    )
    return {"extractor": cfg, "server_url": server_url, "cache_dir": cache_dir}


def request_json(request: urllib.request.Request, timeout: float) -> dict:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            if response.status not in (200, 201):
                raise ValueError("服务器返回 HTTP %s" % response.status)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[-1000:]
        raise ValueError("服务器拒绝请求 HTTP %s：%s" % (exc.code, detail)) from exc
    except urllib.error.URLError as exc:
        raise ValueError("无法连接照片服务器：%s" % exc.reason) from exc
    try:
        return json.loads(body.decode("utf-8"))
    except Exception as exc:
        raise ValueError("服务器返回的不是有效 JSON") from exc


def health(server_url: str) -> dict:
    request = urllib.request.Request(server_url + "/api/v1/health", method="GET")
    return request_json(request, 10)


class Uploader:
    def __init__(self, watcher, server_url: str):
        self.watcher = watcher
        self.server_url = server_url
        self.retry_at = {}
        self.watcher.db.execute("""
            CREATE TABLE IF NOT EXISTS uploads(
              video_id TEXT, offset REAL, upload_id TEXT, sha256 TEXT,
              status TEXT, error TEXT, uploaded_at TEXT,
              PRIMARY KEY(video_id, offset)
            )
        """)
        self.watcher.db.commit()

    @staticmethod
    def upload_id(metadata: dict) -> str:
        logical = "%s|%s|%s" % (metadata["source_video"], metadata["captured_at"], metadata["kind"])
        return hashlib.sha256(logical.encode("utf-8")).hexdigest()[:32]

    def upload_one(self) -> bool:
        rows = self.watcher.db.execute("""
            SELECT f.video_id,f.offset,f.file,f.metadata,f.kind,v.folder,v.status AS video_status
            FROM frames f JOIN videos v ON v.id=f.video_id
            LEFT JOIN uploads u ON u.video_id=f.video_id AND u.offset=f.offset
            WHERE f.status='done' AND v.status<>'source_changed'
              AND (u.status IS NULL OR u.status<>'done')
            ORDER BY CASE f.kind WHEN 'latest' THEN 0 ELSE 1 END,v.start DESC,f.offset
        """)
        for row in rows:
            key = (row["video_id"], row["offset"])
            if self.retry_at.get(key, 0) > time.monotonic():
                continue
            image = Path(row["folder"]) / row["file"]
            try:
                body = image.read_bytes()
                if not body:
                    raise ValueError("本地缓存图片为空，等待重新抽取")
                metadata = json.loads(row["metadata"])
                upload_id = self.upload_id(metadata)
                digest = hashlib.sha256(body).hexdigest()
                encoded = base64.urlsafe_b64encode(
                    json.dumps(metadata, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                ).decode("ascii").rstrip("=")
                request = urllib.request.Request(
                    self.server_url + "/api/v1/frames/" + upload_id,
                    data=body,
                    headers={
                        "Content-Type": "image/jpeg",
                        "Content-Length": str(len(body)),
                        "X-Content-SHA256": digest,
                        "X-Frame-Metadata": encoded,
                    },
                    method="POST",
                )
                result = request_json(request, SERVER_TIMEOUT_SECONDS)
                with self.watcher.db:
                    self.watcher.db.execute(
                        "INSERT OR REPLACE INTO uploads VALUES(?,?,?,?,?,?,?)",
                        (row["video_id"], row["offset"], upload_id, digest, "done", None,
                         datetime.now(BEIJING).isoformat(timespec="milliseconds")),
                    )
                self.retry_at.pop(key, None)
                logging.info("上传%s：%s | %s", "去重确认" if result.get("status") == "duplicate" else "完成", metadata["captured_at"], image.name)
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                with self.watcher.db:
                    self.watcher.db.execute(
                        "INSERT OR REPLACE INTO uploads VALUES(?,?,?,?,?,?,?)",
                        (row["video_id"], row["offset"], None, None, "pending", str(exc)[-1800:], None),
                    )
                self.retry_at[key] = time.monotonic() + RETRY_SECONDS
                logging.error("照片上传失败，将自动重试：%s", exc)
            return True
        return False

    def pending(self) -> int:
        return self.watcher.db.execute("""
            SELECT COUNT(*) FROM frames f JOIN videos v ON v.id=f.video_id
            LEFT JOIN uploads u ON u.video_id=f.video_id AND u.offset=f.offset
            WHERE f.status='done' AND v.status<>'source_changed'
              AND (u.status IS NULL OR u.status<>'done')
        """).fetchone()[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="检查目录、FFmpeg 和服务器连通性")
    parser.add_argument("--once", action="store_true", help="处理当前已有视频后退出")
    args = parser.parse_args()
    watcher = None
    try:
        extractor = load_extractor()
        cfg = load_config(args.config, extractor)
        handler = RotatingFileHandler(str(cfg["cache_dir"] / "client.log"), maxBytes=5 * 1024**2, backupCount=5, encoding="utf-8")
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=[logging.StreamHandler(), handler])
        for tool in ("ffmpeg", "ffprobe"):
            version = extractor.execute([cfg["extractor"][tool], "-version"], 15).stdout.splitlines()[0]
            logging.info(version)
        server = health(cfg["server_url"])
        logging.info("照片服务器正常：%s；已接收 %s 帧；可用 %s GB", cfg["server_url"], server.get("received_frames"), server.get("free_gb"))
        logging.info("视频目录：%s；时间规则：文件名开始时间 + 实际视频帧偏移", cfg["extractor"]["video_dir"])
        if args.check:
            return 0
        with extractor.output_lock(cfg["cache_dir"]):
            watcher = extractor.Watcher(cfg["extractor"])
            uploader = Uploader(watcher, cfg["server_url"])
            started = time.monotonic()
            next_scan = 0.0
            while True:
                if time.monotonic() >= next_scan:
                    try:
                        watcher.scan()
                    except OSError as exc:
                        logging.error("扫描视频目录失败，将重试：%s", exc)
                    next_scan = time.monotonic() + SCAN_SECONDS
                extracted = watcher.work_one()
                uploaded = uploader.upload_one()
                if not extracted and not uploaded:
                    if args.once and time.monotonic() - started >= STABLE_SECONDS + SCAN_SECONDS:
                        break
                    time.sleep(1)
            pending = watcher.incomplete() or uploader.pending() > 0
            logging.info("本批结束：待上传 %d；抽帧状态 %s", uploader.pending(), json.dumps(watcher.summary(), ensure_ascii=False))
            return 1 if pending else 0
    except KeyboardInterrupt:
        logging.info("已停止；下次启动自动继续，原视频未修改")
        return 0
    except Exception as exc:
        print("[错误] %s" % exc, file=sys.stderr)
        return 1
    finally:
        if watcher:
            watcher.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
