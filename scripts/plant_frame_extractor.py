"""Offline video-folder watcher. Python standard library + local FFmpeg/FFprobe.

No platform imports, pip packages, network calls, source deletion or added watermark.
Run with --config CONFIG.json; --once waits for stability then finishes this batch.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager

BEIJING = timezone(timedelta(hours=8))
TIME_RE = re.compile(r"(?<!\d)(20\d{6})_(\d{6})(?!\d)")
PTS_RE = re.compile(r"\bn:\s*0\s+pts:\s*[-\d]+\s+pts_time:([-+\d.eE]+)")
EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".ts", ".m4v"}
DEFAULTS = dict(interval_seconds=300, tail_margin_seconds=2, poll_seconds=10,
                stable_seconds=60, timeout_seconds=120, retry_seconds=60,
                camera_id="CAM01", time_offset_seconds=0, recursive=True,
                expected_duration_seconds=3600, duration_tolerance_seconds=120,
                min_free_gb=2, ffmpeg="bin/ffmpeg.exe", ffprobe="bin/ffprobe.exe")


def parse_start(name):
    match = TIME_RE.search(Path(name).name)
    if not match:
        raise ValueError("文件名缺少 YYYYMMDD_HHMMSS，例如 video_20250912_202911.mp4")
    return datetime.strptime("".join(match.groups()), "%Y%m%d%H%M%S").replace(tzinfo=BEIJING)


def atomic_write(path, content):
    temporary = path.with_name(path.name + ".part")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def signature(path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def tool_path(value, base):
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = base / candidate
    if candidate.is_file():
        return str(candidate.resolve())
    found = shutil.which(value)
    if found:
        return found
    raise ValueError(f"找不到工具 {value}；请提前放入离线目录，不会在线下载")


def load_config(path):
    base = path.resolve().parent
    cfg = {**DEFAULTS, **json.loads(path.read_text(encoding="utf-8-sig"))}
    for key in ("video_dir", "output_dir"):
        folder = Path(cfg[key])
        cfg[key] = (folder if folder.is_absolute() else base / folder).resolve()
    if not cfg["video_dir"].is_dir():
        raise ValueError(f"视频目录不存在：{cfg['video_dir']}")
    if cfg["output_dir"] == cfg["video_dir"] or cfg["output_dir"] in cfg["video_dir"].parents or cfg["video_dir"] in cfg["output_dir"].parents:
        raise ValueError("视频目录与输出目录必须分开，不能互相包含")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", cfg["camera_id"]):
        raise ValueError("camera_id 只允许英文字母、数字、下划线和短横线")
    for key in ("interval_seconds", "poll_seconds", "stable_seconds", "timeout_seconds", "retry_seconds", "tail_margin_seconds"):
        cfg[key] = float(cfg[key])
        if not math.isfinite(float(cfg[key])) or float(cfg[key]) <= 0:
            raise ValueError(f"{key} 必须是正数")
    if float(cfg["interval_seconds"]) < 1:
        raise ValueError("抽帧间隔不得小于 1 秒")
    for key in ("min_free_gb", "expected_duration_seconds", "duration_tolerance_seconds"):
        cfg[key] = float(cfg[key])
        if not math.isfinite(float(cfg[key])) or float(cfg[key]) < 0:
            raise ValueError(f"{key} 不得为负数")
    cfg["time_offset_seconds"] = float(cfg["time_offset_seconds"])
    if not math.isfinite(cfg["time_offset_seconds"]):
        raise ValueError("时间修正必须为有限数值")
    for key in ("ffmpeg", "ffprobe"):
        cfg[key] = tool_path(cfg[key], base)
    cfg["output_dir"].mkdir(parents=True, exist_ok=True)
    return cfg


@contextmanager
def output_lock(root):
    """One process per output directory; OS releases the lock after a crash."""
    with (root / ".extractor.lock").open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise ValueError("这个输出目录已经有抽帧程序运行，请勿重复启动") from exc
        else:
            import fcntl
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise ValueError("这个输出目录已经有抽帧程序运行") from exc
        yield


def windows_readable(path):
    if os.name != "nt":
        return True
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    # Deny write sharing. A recorder still holding a write handle causes failure.
    handle = kernel.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        return False
    kernel.CloseHandle(handle)
    return True


def execute(command, timeout):
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    if result.returncode:
        raise ValueError(result.stderr[-1500:] or f"工具退出码 {result.returncode}")
    return result


def probe(path, cfg):
    result = execute([cfg["ffprobe"], "-v", "error", "-select_streams", "v:0", "-show_entries",
                      "stream=duration,width,height,avg_frame_rate,codec_name,start_time:format=duration,start_time", "-of", "json", str(path)], cfg["timeout_seconds"])
    info = json.loads(result.stdout)
    stream = (info.get("streams") or [{}])[0]
    duration = stream.get("duration")
    if duration in (None, "N/A"):
        duration = info.get("format", {}).get("duration")
    duration = float(duration or 0)
    if not math.isfinite(duration) or duration <= 0 or not stream.get("width"):
        raise ValueError("视频没有有效时长或可读视频流；等待导出完成或确认编码格式")
    expected = cfg["expected_duration_seconds"]
    if expected and abs(duration - expected) > cfg["duration_tolerance_seconds"]:
        raise ValueError(f"视频时长 {duration:.3f}s 不在预期 {expected}±{cfg['duration_tolerance_seconds']}s 范围，暂不处理")
    return {**stream, "duration_seconds": duration, "format_start_time": info.get("format", {}).get("start_time", "0")}


def planned_offsets(duration, interval, margin):
    # Conservative tail, not the nonexistent frame exactly at EOF.
    tail = max(0.0, duration - margin)
    rows = [("latest", round(tail, 6))]
    for i in range(math.ceil(duration / interval)):
        offset = round(i * interval, 6)
        if abs(offset-tail) > 0.000001:
            rows.append(("interval", offset))
    return rows


def extract_one(path, offset, temporary, cfg):
    # Retain normalized input PTS so the time label describes the actual decoded
    # frame, not merely the requested seek position (important for VFR/long GOP).
    # Small decode preroll also accommodates MPEG-TS seeking to the next GOP.
    command = [cfg["ffmpeg"], "-hide_banner", "-nostdin", "-loglevel", "info", "-y",
               "-copyts", "-start_at_zero", "-ss", f"{max(0, offset-10):.6f}", "-threads", "2", "-i", str(path),
               "-map", "0:v:0", "-an", "-sn", "-dn", "-vf", f"select=gte(t\\,{offset:.6f}),showinfo", "-frames:v", "1",
               "-vsync", "0", "-threads", "2", "-q:v", "2", "-f", "image2", str(temporary)]
    result = execute(command, cfg["timeout_seconds"])
    match = PTS_RE.search(result.stderr)
    if not match or not temporary.exists() or temporary.stat().st_size == 0:
        raise ValueError("未能得到图片或实际帧时间；不使用请求偏移冒充真实帧时间")
    actual = float(match.group(1))
    if not math.isfinite(actual) or actual < 0 or abs(actual-offset) > 2:
        raise ValueError(f"帧时间异常：请求 {offset:.3f}s，实际 {actual:.3f}s，请核查视频时间轴")
    return actual


class Watcher:
    def __init__(self, cfg):
        self.cfg = cfg
        self.observed = {}
        self.retry_at = {}
        self.db = sqlite3.connect(cfg["output_dir"] / "state.sqlite3")
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS videos(id TEXT PRIMARY KEY,path TEXT,size INTEGER,mtime INTEGER,settings TEXT,start TEXT,folder TEXT,meta TEXT,status TEXT,error TEXT,created TEXT);
            CREATE TABLE IF NOT EXISTS frames(video_id TEXT,kind TEXT,offset REAL,actual REAL,file TEXT,metadata TEXT,status TEXT,error TEXT,PRIMARY KEY(video_id,offset));
        ''')
        self.settings = json.dumps({key: cfg[key] for key in ("camera_id", "interval_seconds", "tail_margin_seconds", "time_offset_seconds")}, sort_keys=True)
        # Reconcile a crash between publishing an image, committing state and
        # writing the manifest. Never accept a missing/empty output as complete.
        for video in self.db.execute("SELECT * FROM videos WHERE settings=? AND status<>'source_changed'", (self.settings,)).fetchall():
            folder = Path(video["folder"])
            folder.mkdir(parents=True, exist_ok=True)
            for frame in self.db.execute("SELECT * FROM frames WHERE video_id=? AND status='done'", (video["id"],)).fetchall():
                target = folder / frame["file"]
                if not target.is_file() or target.stat().st_size == 0:
                    with self.db:
                        self.db.execute("UPDATE frames SET status='pending',error='输出缺失，等待补抽' WHERE video_id=? AND offset=?", (video["id"], frame["offset"]))
                        self.db.execute("UPDATE videos SET status='pending' WHERE id=?", (video["id"],))
            self.export_manifest(video)

    def scan(self):
        cfg = self.cfg
        if not cfg["video_dir"].is_dir():
            raise OSError(f"视频目录不可访问：{cfg['video_dir']}")
        iterator = cfg["video_dir"].rglob("*") if cfg["recursive"] else cfg["video_dir"].iterdir()
        found = set()
        for path in iterator:
            if path.suffix.lower() not in EXTENSIONS or not path.is_file():
                continue
            path = path.resolve()
            key = str(path)
            found.add(key)
            try:
                stat = signature(path)
            except OSError as exc:
                logging.warning("无法读取文件状态 %s：%s", path, exc)
                self.retry_at[key] = time.monotonic() + cfg["retry_seconds"]
                continue
            previous = self.observed.get(key)
            if previous is None or previous[0] != stat:
                self.observed[key] = (stat, time.monotonic())
                if previous is None:
                    logging.info("发现视频，等待文件稳定：%s", path.name)
                continue
            if time.monotonic()-previous[1] < cfg["stable_seconds"] or time.time()-stat[1]/1e9 < cfg["stable_seconds"]:
                continue
            if self.retry_at.get(key, 0) > time.monotonic() or not windows_readable(path):
                continue
            vid = hashlib.sha256((key + repr(stat) + self.settings).encode()).hexdigest()[:20]
            if self.db.execute("SELECT 1 FROM videos WHERE id=?", (vid,)).fetchone():
                continue
            try:
                start = parse_start(path.name) + timedelta(seconds=cfg["time_offset_seconds"])
                meta = probe(path, cfg)
                if signature(path) != stat:
                    continue
                folder = cfg["output_dir"] / start.strftime("%Y-%m-%d") / (path.stem + "__" + vid)
                folder.mkdir(parents=True, exist_ok=True)
                with self.db:
                    # Keep prior outputs but mark changed source generations obsolete.
                    self.db.execute("UPDATE videos SET status='source_changed' WHERE path=? AND id<>? AND status<>'source_changed'", (key, vid))
                    self.db.execute("INSERT INTO videos VALUES(?,?,?,?,?,?,?,?,?,?,?)", (vid, key, *stat, self.settings, start.isoformat(), str(folder), json.dumps(meta), "pending", None, datetime.now(BEIJING).isoformat()))
                    self.db.executemany("INSERT INTO frames(video_id,kind,offset,status) VALUES(?,?,?,'pending')", [(vid, kind, offset) for kind, offset in planned_offsets(meta["duration_seconds"], cfg["interval_seconds"], cfg["tail_margin_seconds"])])
                logging.info("视频就绪：%s，%.3f 秒，%s×%s", path.name, meta["duration_seconds"], meta.get("width"), meta.get("height"))
                self.retry_at.pop(key, None)
            except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
                logging.warning("暂不处理 %s：%s", path.name, exc)
                self.retry_at[key] = time.monotonic() + cfg["retry_seconds"]
        # Bound watch state when a rotating directory removes old files.
        for key in list(self.observed):
            if key not in found:
                self.observed.pop(key, None)
                self.retry_at.pop(key, None)

    def export_manifest(self, video):
        folder = Path(video["folder"])
        rows = self.db.execute("SELECT * FROM frames WHERE video_id=? ORDER BY offset", (video["id"],)).fetchall()
        frames = [json.loads(row["metadata"]) for row in rows if row["status"] == "done"]
        manifest = {"video_id": video["id"], "source": video["path"], "start_time": video["start"],
                    "source_size": video["size"], "source_mtime_ns": video["mtime"],
                    "settings": json.loads(video["settings"]), "video": json.loads(video["meta"]),
                    "frames": frames, "pending": sum(row["status"] != "done" for row in rows),
                    "errors": [row["error"] for row in rows if row["error"]]}
        atomic_write(folder / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        if frames:
            buffer = io.StringIO(newline="")
            writer = csv.DictWriter(buffer, fieldnames=list(frames[0]))
            writer.writeheader()
            writer.writerows(frames)
            atomic_write(folder / "frames.csv", "\ufeff" + buffer.getvalue())

    def work_one(self):
        rows = self.db.execute("SELECT f.*,v.path,v.folder,v.start,v.size,v.mtime,v.id AS vid,v.meta,v.settings FROM frames f JOIN videos v ON v.id=f.video_id WHERE f.status='pending' AND v.status='pending' AND v.settings=? ORDER BY CASE f.kind WHEN 'latest' THEN 0 ELSE 1 END,v.start DESC,f.offset", (self.settings,))
        for row in rows:
            retry_key = (row["vid"], row["offset"])
            if self.retry_at.get(retry_key, 0) > time.monotonic():
                continue
            path = Path(row["path"])
            temporary = Path(row["folder"]) / f"frame_{row['offset']:.6f}.part.jpg"
            begun = time.monotonic()
            try:
                if signature(path) != (row["size"], row["mtime"]):
                    with self.db:
                        self.db.execute("UPDATE videos SET status='source_changed',error='源视频仍在变化' WHERE id=?", (row["vid"],))
                    logging.warning("源视频变化，暂停旧版本任务并等待重新稳定：%s", path.name)
                    return True
                if shutil.disk_usage(self.cfg["output_dir"]).free < self.cfg["min_free_gb"]*1024**3:
                    raise ValueError("输出磁盘空间不足，暂停抽帧；不删除任何视频或历史图片")
                if not windows_readable(path):
                    raise ValueError("源视频仍被写入或无法读取，等待文件释放")
                actual = extract_one(path, row["offset"], temporary, self.cfg)
                if signature(path) != (row["size"], row["mtime"]):
                    raise ValueError("抽帧期间源视频变化，未发布图片")
                captured = datetime.fromisoformat(row["start"]) + timedelta(seconds=actual)
                filename = f"{self.cfg['camera_id']}_{captured:%Y%m%d_%H%M%S}_{captured.microsecond // 1000:03d}.jpg"
                target = Path(row["folder"]) / filename
                os.replace(temporary, target)
                finished = datetime.now(BEIJING)
                record = dict(video_id=row["vid"], source_video=path.name, camera_id=self.cfg["camera_id"],
                              kind=row["kind"], requested_offset_seconds=row["offset"], actual_offset_seconds=actual,
                              captured_at=captured.isoformat(timespec="milliseconds"),
                              water_time=(captured-timedelta(minutes=24)).isoformat(timespec="milliseconds"),
                              target_time=(captured+timedelta(minutes=24)).isoformat(timespec="milliseconds"),
                              extracted_at=finished.isoformat(timespec="milliseconds"),
                              lead_seconds=round((captured+timedelta(minutes=24)-finished).total_seconds(), 3),
                              elapsed_seconds=round(time.monotonic()-begun, 3), image_file=filename,
                              time_source="filename_start_plus_normalized_video_pts", time_offset_seconds=self.cfg["time_offset_seconds"],
                              processing_version="field_v2", watermark_added=False,
                              original_pixels_preserved=True)
                with self.db:
                    self.db.execute("UPDATE frames SET actual=?,file=?,metadata=?,status='done',error=NULL WHERE video_id=? AND offset=?", (actual, filename, json.dumps(record, ensure_ascii=False), row["vid"], row["offset"]))
                    remaining = self.db.execute("SELECT COUNT(*) FROM frames WHERE video_id=? AND status<>'done'", (row["vid"],)).fetchone()[0]
                    if not remaining:
                        self.db.execute("UPDATE videos SET status='done',error=NULL WHERE id=?", (row["vid"],))
                video = self.db.execute("SELECT * FROM videos WHERE id=?", (row["vid"],)).fetchone()
                self.export_manifest(video)
                self.retry_at.pop(retry_key, None)
                logging.info("%s | %s | 实际偏移 %.3fs | 耗时 %.2fs | %s", row["kind"], path.name, actual, time.monotonic()-begun, filename)
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                with self.db:
                    self.db.execute("UPDATE frames SET error=? WHERE video_id=? AND offset=?", (str(exc)[-1800:], row["vid"], row["offset"]))
                self.retry_at[retry_key] = time.monotonic() + self.cfg["retry_seconds"]
                logging.error("抽帧失败，将重试：%s @%.3fs：%s", path.name, row["offset"], exc)
            finally:
                if temporary.exists():
                    temporary.unlink()  # Only our unfinished output, never source video.
            return True
        return False

    def summary(self):
        return {"videos": [dict(r) for r in self.db.execute("SELECT path,status,error FROM videos ORDER BY start")],
                "frames": [dict(r) for r in self.db.execute("SELECT status,COUNT(*) AS count FROM frames GROUP BY status")]}

    def incomplete(self):
        """Count unregistered/writing files as incomplete too (especially --once)."""
        for key, (stat, _) in self.observed.items():
            vid = hashlib.sha256((key + repr(stat) + self.settings).encode()).hexdigest()[:20]
            video = self.db.execute("SELECT status FROM videos WHERE id=?", (vid,)).fetchone()
            if not video or video["status"] != "done":
                return True
        return bool(self.db.execute("SELECT 1 FROM videos WHERE status='pending' AND settings=? LIMIT 1", (self.settings,)).fetchone())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--once", action="store_true", help="检查一批现有文件，等待稳定后处理；失败需查看日志并重跑")
    parser.add_argument("--check", action="store_true", help="仅检查路径与离线工具，不抽帧")
    args = parser.parse_args()
    watcher = None
    try:
        cfg = load_config(args.config)
        handler = RotatingFileHandler(cfg["output_dir"] / "extractor.log", maxBytes=5*1024**2, backupCount=5, encoding="utf-8")
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=[logging.StreamHandler(), handler])
        for tool in ("ffmpeg", "ffprobe"):
            logging.info(execute([cfg[tool], "-version"], 15).stdout.splitlines()[0])
        logging.info("输入：%s；输出：%s；北京时间；时间修正：%ss", cfg["video_dir"], cfg["output_dir"], cfg["time_offset_seconds"])
        if args.check:
            return 0
        with output_lock(cfg["output_dir"]):
            watcher = Watcher(cfg)
            started = time.monotonic()
            next_scan = 0
            while True:
                if time.monotonic() >= next_scan:
                    try:
                        watcher.scan()
                    except OSError as exc:
                        logging.error("扫描视频目录失败，将重试：%s", exc)
                        if args.once:
                            return 1
                    next_scan = time.monotonic() + cfg["poll_seconds"]
                worked = watcher.work_one()
                if not worked:
                    if args.once and time.monotonic()-started >= cfg["stable_seconds"]+cfg["poll_seconds"]:
                        break
                    time.sleep(min(1, cfg["poll_seconds"]))
            logging.info("本批结束：%s", json.dumps(watcher.summary(), ensure_ascii=False))
            failed = watcher.incomplete()
            if failed:
                logging.warning("仍有未完成、未稳定或失败的视频，请检查日志；再次运行会继续处理")
            return 1 if failed else 0
    except KeyboardInterrupt:
        logging.info("已停止，下次启动按状态继续。源视频未修改。")
        return 0
    except Exception as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 1
    finally:
        if watcher:
            watcher.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
