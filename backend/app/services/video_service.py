"""矾花视频管理与抽帧服务。

图像数据处理流水线的第一环节：
    视频上传 → ffmpeg 按固定间隔抽帧 → 每帧分配绝对时间戳（视频起始时间 + 帧偏移）

帧时间戳是后续滞后对齐的基础：帧时刻 τ 对应 τ + 24 min 的出水浊度标签。
视频与帧文件存于本地文件系统，元数据存 JSON 注册表（不入库，与图像二进制不入库的约定一致）。
"""

import json
import re
import shutil
import subprocess
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO

from app.core.config import get_settings

VIDEO_DIR = Path("storage/floc_videos")
FRAMES_DIR = Path("storage/floc_frames")
REGISTRY_PATH = VIDEO_DIR / "videos.json"

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv"}
FFMPEG_TIMEOUT_SECONDS = 900

# 时间水印字体（缺失时自动跳过水印，不阻塞抽帧）
DRAWTEXT_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _timestamp_filter(label: str) -> str | None:
    """把帧的绝对时刻烧录到画面右下角（白字黑底，便于人工核对与留档）。"""
    if not Path(DRAWTEXT_FONT).exists():
        return None
    escaped = label.replace(":", r"\:")
    return (
        f"drawtext=fontfile={DRAWTEXT_FONT}:text='{escaped}'"
        ":x=w-tw-28:y=h-th-20:fontsize=44:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=14"
    )

# 从文件名猜测视频起始时间，如 20250901_172000 / 2025-09-01 17-20-00
_FILENAME_TIME_PATTERN = re.compile(
    r"(20\d{2})[-_.年]?(\d{1,2})[-_.月]?(\d{1,2})[日]?[-_ T.]?(\d{2})[-_:.时]?(\d{2})[-_:.分]?(\d{2})?"
)


def _load_registry() -> dict[str, Any]:
    if REGISTRY_PATH.exists():
        try:
            return json.loads(REGISTRY_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _save_registry(registry: dict[str, Any]) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(json.dumps(registry, ensure_ascii=False, indent=2))


def _probe(path: Path) -> dict[str, Any]:
    """用 ffprobe 读取视频时长/分辨率/帧率。"""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height,avg_frame_rate",
            "-show_entries", "format=duration",
            "-of", "json", str(path),
        ],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0:
        raise ValueError(f"无法解析视频文件：{result.stderr[:200]}")
    info = json.loads(result.stdout)
    stream = (info.get("streams") or [{}])[0]
    rate = stream.get("avg_frame_rate", "0/1")
    try:
        num, den = rate.split("/")
        fps = round(float(num) / float(den), 2) if float(den) else 0.0
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    return {
        "duration_seconds": round(float(info.get("format", {}).get("duration", 0.0)), 1),
        "width": stream.get("width"),
        "height": stream.get("height"),
        "fps": fps,
    }


def guess_start_time(filename: str) -> str | None:
    match = _FILENAME_TIME_PATTERN.search(filename)
    if not match:
        return None
    year, month, day, hour, minute, second = match.groups()
    try:
        return datetime(
            int(year), int(month), int(day), int(hour), int(minute), int(second or 0)
        ).isoformat()
    except ValueError:
        return None


def _register(path: Path, name: str, source: str) -> dict[str, Any]:
    meta = _probe(path)
    entry = {
        "video_id": f"vid-{uuid.uuid4().hex[:10]}",
        "name": name,
        "path": str(path),
        "source": source,  # manual: 手动拷入目录 / upload: 网页上传
        "size_bytes": path.stat().st_size,
        "uploaded_at": datetime.now().isoformat(timespec="seconds"),
        "guessed_start_time": guess_start_time(name),
        "frame_count": 0,
        "start_time": None,
        "interval_seconds": None,
        "camera_id": None,
        **meta,
    }
    registry = _load_registry()
    registry[entry["video_id"]] = entry
    _save_registry(registry)
    return entry


def _check_free_disk() -> None:
    min_free = int(get_settings().min_free_disk_gb * 1024**3)
    free = _free_disk_bytes()
    if free is not None and free < min_free:
        raise ValueError(f"服务器剩余磁盘不足（{free / 1024**3:.1f} GB），已拒绝以保护系统")


def _free_disk_bytes() -> int | None:
    try:
        return shutil.disk_usage(VIDEO_DIR.parent if VIDEO_DIR.exists() else ".").free
    except OSError:
        return None


def save_video(filename: str, fileobj: BinaryIO) -> dict[str, Any]:
    settings = get_settings()

    # 文件名净化：仅取末段并去除路径分隔符，防目录穿越（如 ../../etc/x.mp4）
    safe_name = Path(filename).name.replace("\\", "_").strip()
    if not safe_name or safe_name in (".", ".."):
        raise ValueError("非法的视频文件名")
    extension = Path(safe_name).suffix.lower()
    if extension not in ALLOWED_VIDEO_EXTENSIONS:
        raise ValueError("仅支持 mp4 / avi / mov / mkv 格式的视频文件")

    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    # 落盘目标必须仍在 VIDEO_DIR 内（净化后再校验一次，纵深防御）
    dest = (VIDEO_DIR / safe_name).resolve()
    if dest.parent != VIDEO_DIR.resolve():
        raise ValueError("非法的视频文件名")
    _check_free_disk()
    # 同名视频拒绝覆盖：防止误传覆盖大文件原片，需先在列表中删除旧视频
    if dest.exists():
        raise ValueError(f"同名视频已存在（{safe_name}），如需替换请先删除原视频再上传")

    # 流式落盘：同时限制大小上限并持续保留磁盘余量。
    # 每写一块都检查剩余磁盘，一旦低于 min_free_disk_gb 立即中止，
    # 等价于为系统预留「min_free_disk_gb」余量，避免接近上限的上传把盘写满。
    max_bytes = int(settings.max_video_upload_gb * 1024**3)
    min_free = int(settings.min_free_disk_gb * 1024**3)
    written = 0
    try:
        with dest.open("wb") as out:
            while True:
                chunk = fileobj.read(8 * 1024 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise ValueError(f"视频超过上限 {settings.max_video_upload_gb} GB，已中止上传")
                free = _free_disk_bytes()
                if free is not None and free < min_free:
                    raise ValueError(
                        f"上传将使剩余磁盘低于 {settings.min_free_disk_gb} GB，已中止以保护系统"
                    )
                out.write(chunk)
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    try:
        return _register(dest, safe_name, source="upload")
    except Exception:
        dest.unlink(missing_ok=True)
        raise


def _scan_local_videos() -> None:
    """扫描 floc_videos 目录，把手动拷入的视频自动注册（大文件推荐直接拷贝而非网页上传）。"""
    if not VIDEO_DIR.exists():
        return
    registry = _load_registry()
    known_paths = {entry["path"] for entry in registry.values()}
    for path in sorted(VIDEO_DIR.iterdir()):
        if path.suffix.lower() not in ALLOWED_VIDEO_EXTENSIONS or str(path) in known_paths:
            continue
        try:
            _register(path, path.name, source="manual")
        except Exception:  # noqa: BLE001 个别损坏文件不阻塞列表
            continue
    # 文件不在了：有抽帧的标记「原片已删」保留帧；没有抽帧的直接清掉记录
    registry = _load_registry()
    changed = False
    for vid in list(registry.keys()):
        entry = registry[vid]
        if entry.get("file_deleted") or Path(entry["path"]).exists():
            continue
        if entry.get("frame_count", 0) > 0:
            entry["file_deleted"] = True
        else:
            registry.pop(vid)
        changed = True
    if changed:
        _save_registry(registry)


def list_videos() -> list[dict[str, Any]]:
    _scan_local_videos()
    return sorted(_load_registry().values(), key=lambda v: v["name"])


def _remove_video_file(path: str) -> None:
    """删除原片文件；远程上传视频 path 为空，跳过（避免空路径误删当前目录）。"""
    if path and Path(path).is_file():
        Path(path).unlink(missing_ok=True)


def delete_video(video_id: str) -> str:
    """全部删除：原片 + 全部抽帧 + 注册记录。"""
    registry = _load_registry()
    entry = registry.pop(video_id, None)
    if entry is None:
        raise FileNotFoundError("视频不存在或已删除")
    _remove_video_file(entry.get("path", ""))
    shutil.rmtree(FRAMES_DIR / video_id, ignore_errors=True)
    _save_registry(registry)
    return entry["name"]


def delete_video_file_only(video_id: str) -> str:
    """仅删除原片腾空间，保留抽帧与记录（磁盘空间有限时的常规归档操作）。"""
    registry = _load_registry()
    entry = registry.get(video_id)
    if entry is None:
        raise FileNotFoundError("视频不存在或已删除")
    if entry.get("frame_count", 0) == 0:
        raise ValueError("该视频还没有抽帧，仅删原片会导致数据全部丢失；请先抽帧或使用「全部删除」")
    _remove_video_file(entry.get("path", ""))
    entry["file_deleted"] = True
    registry[video_id] = entry
    _save_registry(registry)
    return entry["name"]


def extract_frames(
    video_id: str,
    start_time: datetime,
    interval_seconds: float,
    camera_id: str | None = None,
) -> dict[str, Any]:
    """ffmpeg 按固定间隔抽帧，并为每帧分配绝对时间戳。"""
    registry = _load_registry()
    entry = registry.get(video_id)
    if entry is None:
        raise FileNotFoundError("视频不存在或已删除")
    if entry.get("file_deleted"):
        raise ValueError("该视频原片已删除，无法重新抽帧；已有抽帧仍可查看和筛查")
    if interval_seconds <= 0:
        raise ValueError("抽帧间隔必须大于 0 秒")

    frames_dir = FRAMES_DIR / video_id
    shutil.rmtree(frames_dir, ignore_errors=True)  # 重新抽帧时清空旧帧
    frames_dir.mkdir(parents=True, exist_ok=True)

    duration = float(entry.get("duration_seconds") or 0.0)
    if interval_seconds >= 10 and duration > 0:
        # 大间隔：逐帧关键帧定位（-ss 输入侧 seek），避免整片解码长视频；
        # 文件名带时间戳，画面右下角烧录该帧绝对时刻
        offset = 0.0
        index = 1
        while offset < duration:
            image_time = start_time + timedelta(seconds=offset)
            out_name = f"frame_{index:05d}_{image_time.strftime('%Y%m%dT%H%M%S')}.jpg"
            cmd = ["ffmpeg", "-y", "-ss", f"{offset:.3f}", "-i", entry["path"], "-frames:v", "1", "-q:v", "2"]
            text_filter = _timestamp_filter(image_time.strftime("%Y-%m-%d %H:%M:%S"))
            if text_filter:
                cmd += ["-vf", text_filter]
            result = subprocess.run(
                cmd + [str(frames_dir / out_name)],
                capture_output=True, text=True, timeout=120,
            )
            if result.returncode != 0:
                raise ValueError(f"ffmpeg 抽帧失败（{offset:.0f}s 处）：{result.stderr[-200:]}")
            offset += interval_seconds
            index += 1
    else:
        # 小间隔：fps 滤镜一次完成，水印用 pts+localtime 自动展开为各帧时刻
        filters = [f"fps=1/{interval_seconds}"]
        epoch_filter = _timestamp_filter("")
        if epoch_filter:
            epoch = int(start_time.timestamp())
            filters.append(
                epoch_filter.replace("text=''", f"text='%{{pts\\:localtime\\:{epoch}}}'")
            )
        result = subprocess.run(
            [
                "ffmpeg", "-y", "-i", entry["path"],
                "-vf", ",".join(filters),
                "-q:v", "2",
                str(frames_dir / "frame_%05d.jpg"),
            ],
            capture_output=True, text=True, timeout=FFMPEG_TIMEOUT_SECONDS,
        )
        if result.returncode != 0:
            raise ValueError(f"ffmpeg 抽帧失败：{result.stderr[-300:]}")
        # 统一文件名格式：补上时间戳后缀
        for i, path in enumerate(sorted(frames_dir.glob("frame_*.jpg"))):
            image_time = start_time + timedelta(seconds=i * interval_seconds)
            path.rename(frames_dir / f"frame_{i + 1:05d}_{image_time.strftime('%Y%m%dT%H%M%S')}.jpg")

    frame_files = sorted(frames_dir.glob("frame_*.jpg"))
    frames: list[dict[str, Any]] = []
    for i, path in enumerate(frame_files):
        image_time = start_time + timedelta(seconds=i * interval_seconds)
        frames.append(
            {
                "image_id": f"{video_id}-f{i:05d}",
                "image_time": image_time.isoformat(timespec="seconds"),
                # 滞后对齐：帧时刻 τ 对应 τ + 24 min 的出水浊度
                "target_time": (image_time + timedelta(minutes=24)).isoformat(timespec="seconds"),
                "file_name": path.name,
                "video_id": video_id,
                "camera_id": camera_id,
            }
        )
    (frames_dir / "frames.json").write_text(json.dumps(frames, ensure_ascii=False, indent=2))

    entry.update(
        frame_count=len(frames),
        start_time=start_time.isoformat(timespec="seconds"),
        interval_seconds=interval_seconds,
        camera_id=camera_id,
    )
    registry[video_id] = entry
    _save_registry(registry)
    return {"video_id": video_id, "frame_count": len(frames), "frames": frames}


# ---------- 远程抽帧接收（Windows 等其他机器抽帧后上传帧，免传视频） ----------

def _watermark_jpeg(content: bytes, label: str) -> bytes:
    """在帧右下角烧录时间戳（服务器端做，免去 Windows 字体处理）。失败则返回原图。"""
    try:
        import io

        from PIL import Image, ImageDraw, ImageFont

        img = Image.open(io.BytesIO(content)).convert("RGB")
        draw = ImageDraw.Draw(img)
        size = max(18, img.width // 42)
        try:
            font = ImageFont.truetype(DRAWTEXT_FONT, size)
        except OSError:
            font = ImageFont.load_default()
        box = draw.textbbox((0, 0), label, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
        x, y = img.width - tw - 24, img.height - th - 20
        draw.rectangle([x - 12, y - 10, x + tw + 12, y + th + 12], fill=(16, 36, 71))
        draw.text((x, y), label, fill=(230, 241, 255), font=font)
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=90)
        return out.getvalue()
    except Exception:  # noqa: BLE001 水印失败不应阻断接收
        return content


def ingest_init(
    name: str,
    start_time: datetime,
    interval_seconds: float,
    camera_id: str | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """开始一次远程帧接收会话，返回 video_id。视频留在远程，服务器只存帧。"""
    if interval_seconds <= 0:
        raise ValueError("抽帧间隔必须大于 0 秒")
    meta = meta or {}
    video_id = f"vid-{uuid.uuid4().hex[:10]}"
    entry = {
        "video_id": video_id,
        "name": name,
        "path": "",  # 视频在远程机器，不在服务器
        "source": "ingest",
        "size_bytes": int(meta.get("size_bytes") or 0),
        "uploaded_at": datetime.now().isoformat(timespec="seconds"),
        "guessed_start_time": guess_start_time(name),
        "frame_count": 0,
        "start_time": start_time.isoformat(timespec="seconds"),
        "interval_seconds": interval_seconds,
        "camera_id": camera_id,
        "file_deleted": True,  # 原片在远程，不可在服务器重新抽帧
        "duration_seconds": meta.get("duration_seconds"),
        "width": meta.get("width"),
        "height": meta.get("height"),
        "fps": meta.get("fps", 0),
    }
    (FRAMES_DIR / video_id).mkdir(parents=True, exist_ok=True)
    registry = _load_registry()
    registry[video_id] = entry
    _save_registry(registry)
    return entry


def ingest_frame(video_id: str, index: int, content: bytes) -> None:
    """接收第 index 帧（0 基），按起始时间 + index×间隔计算时刻并烧录水印后保存。"""
    registry = _load_registry()
    entry = registry.get(video_id)
    if entry is None:
        raise FileNotFoundError("接收会话不存在")
    start = datetime.fromisoformat(entry["start_time"])
    image_time = start + timedelta(seconds=index * entry["interval_seconds"])
    stamped = _watermark_jpeg(content, image_time.strftime("%Y-%m-%d %H:%M:%S"))
    fname = f"frame_{index + 1:05d}_{image_time.strftime('%Y%m%dT%H%M%S')}.jpg"
    (FRAMES_DIR / video_id / fname).write_bytes(stamped)


def ingest_done(video_id: str) -> dict[str, Any]:
    """收尾：按已收到的帧文件生成帧元数据，更新注册表帧数。"""
    registry = _load_registry()
    entry = registry.get(video_id)
    if entry is None:
        raise FileNotFoundError("接收会话不存在")
    frames_dir = FRAMES_DIR / video_id
    frames: list[dict[str, Any]] = []
    for i, path in enumerate(sorted(frames_dir.glob("frame_*.jpg"))):
        match = re.search(r"_(\d{8}T\d{6})\.jpg$", path.name)
        image_time = (
            datetime.strptime(match.group(1), "%Y%m%dT%H%M%S")
            if match
            else datetime.fromisoformat(entry["start_time"]) + timedelta(seconds=i * entry["interval_seconds"])
        )
        frames.append(
            {
                "image_id": f"{video_id}-f{i:05d}",
                "image_time": image_time.isoformat(timespec="seconds"),
                "target_time": (image_time + timedelta(minutes=24)).isoformat(timespec="seconds"),
                "file_name": path.name,
                "video_id": video_id,
                "camera_id": entry.get("camera_id"),
            }
        )
    (frames_dir / "frames.json").write_text(json.dumps(frames, ensure_ascii=False, indent=2))
    entry["frame_count"] = len(frames)
    registry[video_id] = entry
    _save_registry(registry)
    return {"video_id": video_id, "frame_count": len(frames)}


def screen_frames(video_id: str) -> dict[str, Any]:
    """对某视频的全部抽帧做质量筛查，结果写回帧元数据。"""
    from app.services import frame_quality

    frames = list_frames(video_id)
    if not frames:
        raise FileNotFoundError("该视频还没有抽帧，请先抽帧再筛查")

    frames_dir = FRAMES_DIR / video_id
    label_counts: dict[str, int] = {}
    for frame in frames:
        path = frames_dir / frame["file_name"]
        if not path.exists():
            frame.update(quality_label="文件缺失", quality_passed=False, quality_score=0.0)
        else:
            frame.update(frame_quality.assess_frame(path))
        label_counts[frame["quality_label"]] = label_counts.get(frame["quality_label"], 0) + 1

    (frames_dir / "frames.json").write_text(json.dumps(frames, ensure_ascii=False, indent=2))

    passed = sum(1 for f in frames if f.get("quality_passed"))
    registry = _load_registry()
    if video_id in registry:
        registry[video_id]["screened_at"] = datetime.now().isoformat(timespec="seconds")
        registry[video_id]["passed_count"] = passed
        _save_registry(registry)
    return {
        "video_id": video_id,
        "total": len(frames),
        "passed": passed,
        "label_counts": label_counts,
        "frames": frames,
    }


def list_frames(video_id: str) -> list[dict[str, Any]]:
    frames_path = FRAMES_DIR / video_id / "frames.json"
    if not frames_path.exists():
        return []
    try:
        return json.loads(frames_path.read_text())
    except (json.JSONDecodeError, OSError):
        return []


# ---------- 服务器端批量抽帧（硬盘插服务器，网页触发） ----------

def _count_videos(path: Path) -> int:
    try:
        return sum(1 for x in path.iterdir() if x.suffix.lower() in ALLOWED_VIDEO_EXTENSIONS)
    except (PermissionError, OSError):
        return 0


def _allowed_roots() -> list[Path]:
    return get_settings().video_source_roots


def _root_for(p: Path) -> Path | None:
    """返回 p 所属的白名单根（p 在某个根之下或就是该根），否则 None。"""
    for root in _allowed_roots():
        if p == root or root in p.parents:
            return root
    return None


def browse_dir(path: str | None) -> dict[str, Any]:
    """浏览服务器目录，但**限定在白名单根目录内**。

    path 为空 → 返回各允许根作为顶层入口；
    path 在某个根之下 → 列子文件夹，"上一级" 最多回到该根（不能上溯到根以上）。
    """
    roots = _allowed_roots()
    # 顶层：列出允许的根目录
    if not path:
        return {
            "path": "", "parent": None,
            "dirs": [
                {"name": str(r), "path": str(r), "video_count": _count_videos(r)}
                for r in roots if r.is_dir()
            ],
            "video_count": 0,
            "is_root_list": True,
        }
    p = Path(path).expanduser().resolve()
    root = _root_for(p)
    if root is None or not p.is_dir():
        # 越界或无效 → 退回顶层根列表
        return browse_dir(None)
    dirs: list[dict[str, Any]] = []
    try:
        for child in sorted(p.iterdir(), key=lambda c: c.name.lower()):
            if child.is_dir() and not child.name.startswith("."):
                dirs.append({"name": child.name, "path": str(child), "video_count": _count_videos(child)})
    except (PermissionError, OSError):
        pass
    # 在根处则上一级回到根列表（parent=""），否则回上级目录
    parent = "" if p == root else str(p.parent)
    return {"path": str(p), "parent": parent, "dirs": dirs, "video_count": _count_videos(p), "is_root_list": False}


_batch_lock = threading.Lock()
_batch_state: dict[str, Any] = {
    "status": "idle", "started_at": None, "finished_at": None,
    "progress": None, "summary": None, "error": None,
}


def get_batch_state() -> dict[str, Any]:
    with _batch_lock:
        return dict(_batch_state)


def start_batch_extract(
    source: str, interval_seconds: float, time_offset: float, camera_id: str | None, screen: bool
) -> dict[str, Any]:
    """启动后台批量抽帧任务：扫描白名单源目录所有视频，逐个抽帧入库（已抽过的跳过）。"""
    from datetime import timedelta

    src = Path(source).expanduser().resolve()
    if _root_for(src) is None:
        raise ValueError("视频源目录不在允许的根目录内（VIDEO_SOURCE_DIRS）")
    if not src.is_dir():
        raise ValueError(f"目录不存在或未挂载：{source}")
    if interval_seconds <= 0:
        raise ValueError("抽帧间隔必须大于 0 秒")
    _check_free_disk()

    with _batch_lock:
        if _batch_state["status"] == "running":
            return dict(_batch_state)
        _batch_state.update(status="running", started_at=datetime.now().isoformat(timespec="seconds"),
                            finished_at=None, progress={"current": 0, "total": 0, "message": "扫描中"},
                            summary=None, error=None)

    def _run() -> None:
        try:
            videos = sorted(p for p in src.iterdir() if p.suffix.lower() in ALLOWED_VIDEO_EXTENSIONS)
            existing = {}
            for e in list_videos():
                try:
                    existing[str(Path(e["path"]).resolve())] = e
                except OSError:
                    continue
            total, extracted, skipped, total_frames = len(videos), 0, 0, 0
            for i, vp in enumerate(videos):
                with _batch_lock:
                    _batch_state["progress"] = {"current": i, "total": total, "message": f"处理 {vp.name}"}
                abspath = str(vp.resolve())
                entry = existing.get(abspath)
                if entry and entry.get("frame_count", 0) > 0:
                    skipped += 1
                    continue
                guessed = guess_start_time(vp.name)
                if not guessed:
                    skipped += 1
                    continue
                start_time = datetime.fromisoformat(guessed) + timedelta(seconds=time_offset)
                try:
                    if entry is None:
                        entry = _register(vp.resolve(), vp.name, source="server")
                    res = extract_frames(entry["video_id"], start_time, interval_seconds, camera_id)
                    if screen:
                        screen_frames(entry["video_id"])
                    extracted += 1
                    total_frames += res["frame_count"]
                except Exception:  # noqa: BLE001 单个视频失败不中断整批
                    continue
            with _batch_lock:
                _batch_state.update(
                    status="done", finished_at=datetime.now().isoformat(timespec="seconds"),
                    progress=None,
                    summary={"total": total, "extracted": extracted, "skipped": skipped, "frames": total_frames},
                )
        except Exception as exc:  # noqa: BLE001
            with _batch_lock:
                _batch_state.update(status="error", finished_at=datetime.now().isoformat(timespec="seconds"),
                                    error=str(exc))

    threading.Thread(target=_run, daemon=True).start()
    return get_batch_state()


def frame_file_path(video_id: str, file_name: str) -> Path:
    # 防路径穿越：兼容历史抽帧名及离线现场抽帧的稳定 upload_id 文件名。
    if not re.fullmatch(r"(?:frame_\d{5}(?:_\d{8}T\d{6})?|field_[a-f0-9]{32})\.jpg", file_name):
        raise FileNotFoundError("非法的帧文件名")
    path = FRAMES_DIR / video_id / file_name
    if not path.exists():
        raise FileNotFoundError("帧文件不存在")
    return path
