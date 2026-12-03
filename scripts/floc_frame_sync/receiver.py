"""Offline LAN receiver for floc frames. Python 3.8+ standard library only."""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import threading
from urllib.parse import urlparse


BEIJING = timezone(timedelta(hours=8))
PORT = 8765
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MIN_FREE_BYTES = 2 * 1024**3
UPLOAD_ID_RE = re.compile(r"^[a-f0-9]{32}$")
SAVE_LOCK = threading.Lock()


class ReceiverServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def atomic_text(path: Path, content: str) -> None:
    temporary = path.with_name(path.name + ".part")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(str(temporary), str(path))


def load_config(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if set(data) != {"save_dir"}:
        raise ValueError("server_config.json 只能包含 save_dir")
    save_dir = Path(str(data["save_dir"]).strip())
    if not save_dir.is_absolute():
        save_dir = path.resolve().parent / save_dir
    save_dir = save_dir.resolve()
    save_dir.mkdir(parents=True, exist_ok=True)
    probe = save_dir / ".write_test.tmp"
    try:
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError as exc:
        raise ValueError("照片保存目录不可写：%s" % save_dir) from exc
    return {"save_dir": save_dir}


@contextmanager
def output_lock(root: Path):
    path = root / ".receiver.lock"
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise ValueError("照片接收服务已经运行，请勿重复启动") from exc
        else:
            import fcntl
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise ValueError("照片接收服务已经运行") from exc
        yield


def connect_db(root: Path) -> sqlite3.Connection:
    db = sqlite3.connect(str(root / "receiver.sqlite3"), timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""
        CREATE TABLE IF NOT EXISTS frames(
          upload_id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, file TEXT NOT NULL,
          captured_at TEXT NOT NULL, source_video TEXT NOT NULL,
          metadata TEXT NOT NULL, received_at TEXT NOT NULL
        )
    """)
    db.commit()
    return db


def decode_metadata(value: str) -> dict:
    if not value or len(value) > 16384:
        raise ValueError("缺少或超长的帧元数据")
    padding = "=" * (-len(value) % 4)
    try:
        raw = base64.urlsafe_b64decode((value + padding).encode("ascii"))
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise ValueError("帧元数据不是有效的 UTF-8 JSON") from exc
    required = {"captured_at", "source_video", "kind", "actual_offset_seconds", "time_source"}
    if not required.issubset(data):
        raise ValueError("帧元数据字段不完整")
    captured = datetime.fromisoformat(str(data["captured_at"]))
    if captured.tzinfo is None:
        raise ValueError("captured_at 必须包含时区")
    captured = captured.astimezone(BEIJING)
    if not 2000 <= captured.year <= 2100:
        raise ValueError("captured_at 超出允许范围")
    if data["kind"] not in ("interval", "latest"):
        raise ValueError("未知帧类型")
    offset = float(data["actual_offset_seconds"])
    if not math.isfinite(offset) or offset < 0 or offset > 86400:
        raise ValueError("视频帧偏移无效")
    if data["time_source"] != "filename_start_plus_normalized_video_pts":
        raise ValueError("拒绝非文件名时间规则的图片")
    if data.get("watermark_added") not in (None, False):
        raise ValueError("接收端只接受未新增水印的原始抽帧")
    data["captured_at"] = captured.isoformat(timespec="milliseconds")
    data["source_video"] = Path(str(data["source_video"])).name
    data.setdefault("processing_version", "field_v2")
    data.setdefault("watermark_added", False)
    data.setdefault("original_pixels_preserved", True)
    return data


def receive_frame(root: Path, upload_id: str, expected_sha: str, metadata: dict, body: bytes) -> tuple[dict, bool]:
    if not UPLOAD_ID_RE.fullmatch(upload_id):
        raise ValueError("upload_id 格式错误")
    if not re.fullmatch(r"[a-f0-9]{64}", expected_sha or ""):
        raise ValueError("图片摘要格式错误")
    if not body or len(body) > MAX_IMAGE_BYTES:
        raise ValueError("图片为空或超过 20 MB")
    if not (body.startswith(b"\xff\xd8") and body.endswith(b"\xff\xd9")):
        raise ValueError("只接收完整 JPEG 图片")
    actual_sha = hashlib.sha256(body).hexdigest()
    if actual_sha != expected_sha:
        raise ValueError("图片摘要不一致，传输可能不完整")
    captured = datetime.fromisoformat(metadata["captured_at"]).astimezone(BEIJING)
    relative_dir = Path("images") / captured.strftime("%Y-%m-%d")
    filename = "CAM01_%s_%03d_%s.jpg" % (
        captured.strftime("%Y%m%d_%H%M%S"), captured.microsecond // 1000, upload_id[:8]
    )
    target = root / relative_dir / filename
    relative = str(relative_dir / filename).replace("\\", "/")

    with SAVE_LOCK:
        db = connect_db(root)
        try:
            prior = db.execute("SELECT * FROM frames WHERE upload_id=?", (upload_id,)).fetchone()
            if prior:
                prior_path = root / prior["file"]
                if prior["sha256"] != actual_sha:
                    raise RuntimeError("同一 upload_id 对应不同图片")
                if prior_path.is_file() and prior_path.stat().st_size > 0:
                    return {"status": "duplicate", "upload_id": upload_id, "file": prior["file"]}, True
            if shutil.disk_usage(str(root)).free < MIN_FREE_BYTES + len(body):
                raise OSError("服务器照片磁盘剩余空间不足 2 GB")
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + ".part")
            with temporary.open("wb") as handle:
                handle.write(body)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(str(temporary), str(target))
            received_at = datetime.now(BEIJING).isoformat(timespec="milliseconds")
            record = dict(metadata)
            record.update(upload_id=upload_id, sha256=actual_sha, image_file=relative, received_at=received_at)
            atomic_text(target.with_suffix(".json"), json.dumps(record, ensure_ascii=False, indent=2))
            with db:
                db.execute(
                    "INSERT OR REPLACE INTO frames VALUES(?,?,?,?,?,?,?)",
                    (upload_id, actual_sha, relative, record["captured_at"], record["source_video"],
                     json.dumps(record, ensure_ascii=False), received_at),
                )
            return {"status": "stored", "upload_id": upload_id, "file": relative}, False
        finally:
            db.close()


def make_handler(root: Path):
    class Handler(BaseHTTPRequestHandler):
        server_version = "FlocFrameReceiver/1.0"

        def json_response(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if urlparse(self.path).path not in ("/health", "/api/v1/health"):
                self.json_response(404, {"detail": "not found"})
                return
            db = connect_db(root)
            try:
                count = db.execute("SELECT COUNT(*) FROM frames").fetchone()[0]
            finally:
                db.close()
            self.json_response(200, {
                "status": "ok", "service": "floc-frame-receiver", "version": "1.0",
                "received_frames": count, "free_gb": round(shutil.disk_usage(str(root)).free / 1024**3, 2),
            })

        def do_POST(self):
            path = urlparse(self.path).path
            prefix = "/api/v1/frames/"
            if not path.startswith(prefix):
                self.json_response(404, {"detail": "not found"})
                return
            upload_id = path[len(prefix):]
            try:
                length = int(self.headers.get("Content-Length", "-1"))
                if length < 1 or length > MAX_IMAGE_BYTES:
                    raise ValueError("Content-Length 无效或图片超过 20 MB")
                if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "image/jpeg":
                    raise ValueError("Content-Type 必须是 image/jpeg")
                metadata = decode_metadata(self.headers.get("X-Frame-Metadata", ""))
                body = self.rfile.read(length)
                if len(body) != length:
                    raise ValueError("图片传输不完整")
                result, duplicate = receive_frame(root, upload_id, self.headers.get("X-Content-SHA256", ""), metadata, body)
                logging.info("%s | %s | %s", result["status"], metadata["captured_at"], metadata["source_video"])
                self.json_response(200 if duplicate else 201, result)
            except RuntimeError as exc:
                self.json_response(409, {"detail": str(exc)})
            except (ValueError, OSError) as exc:
                logging.warning("拒绝图片：%s", exc)
                self.json_response(400 if isinstance(exc, ValueError) else 507, {"detail": str(exc)})

        def log_message(self, fmt, *args):
            logging.info("%s | %s", self.client_address[0], fmt % args)

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="只检查保存目录，不启动服务")
    args = parser.parse_args()
    try:
        cfg = load_config(args.config)
        log = RotatingFileHandler(str(cfg["save_dir"] / "receiver.log"), maxBytes=5 * 1024**2, backupCount=5, encoding="utf-8")
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=[logging.StreamHandler(), log])
        db = connect_db(cfg["save_dir"])
        db.close()
        if args.check:
            probe_server = ReceiverServer(("0.0.0.0", PORT), make_handler(cfg["save_dir"]))
            probe_server.server_close()
            print("检查通过：%s，可用 %.2f GB，固定端口 %d" % (
                cfg["save_dir"], shutil.disk_usage(str(cfg["save_dir"])).free / 1024**3, PORT
            ))
            return 0
        with output_lock(cfg["save_dir"]):
            server = ReceiverServer(("0.0.0.0", PORT), make_handler(cfg["save_dir"]))
            logging.info("照片接收服务已启动：http://0.0.0.0:%d；保存到 %s", PORT, cfg["save_dir"])
            try:
                server.serve_forever(poll_interval=0.5)
            except KeyboardInterrupt:
                logging.info("照片接收服务已停止")
            finally:
                server.server_close()
        return 0
    except Exception as exc:
        print("[错误] %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
