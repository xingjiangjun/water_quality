"""矾花视频抽帧并上传（在视频所在机器上运行，如 Windows）。

适用场景：视频挂在你自己的电脑（Windows）硬盘上，后端部署在另一台服务器。
本脚本在本地抽帧（帧很小），通过网络把帧自动上传到服务器，
免去把 GB 级视频传到服务器、再逐个删除的麻烦。时间水印由服务器端烧录。

依赖：
    1) Python 3.8+
    2) ffmpeg（Windows 版，ffmpeg.exe 放进 PATH，或用 --ffmpeg 指定路径）
       下载：https://www.gyan.dev/ffmpeg/builds/  （选 release full 版）
    3) requests 库：  pip install requests

视频文件名需形如 video_20250908_222010（2025-09-08 22:20:10 开始）。

用法（在 Windows 命令行 / PowerShell）：
    python extract_and_upload.py --video-dir "F:\\recordings" --server http://10.113.244.132:5173 ^
        --ffmpeg "C:\\...\\ffmpeg.exe" --ffprobe "C:\\...\\ffprobe.exe" ^
        --interval 300 --time-offset -59 --screen

说明：
    --server      服务器地址。指向前端（5173，已开放局域网，会自动转发到后端）。
    --interval    抽帧间隔秒，默认 300（5 分钟一帧）
    --camera-id   相机编号
    --time-offset 起始时间偏移秒，修正相机画面时钟与文件名的差（如 -59）
    --ffmpeg / --ffprobe  指定可执行文件路径（默认在 PATH 中查找）
    --screen      上传后顺带质量筛查
    --force       已处理过的视频也重新抽（默认自动跳过）

抽帧采用「快速跳转」（只读取每帧附近，不解码整段视频），并自动跳过服务器上
已处理的视频，可随时 Ctrl+C 中断、重跑续传。
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

try:
    import requests
except ImportError:
    print("缺少 requests 库，请先执行：pip install requests")
    sys.exit(1)

VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv"}
_TIME_RE = re.compile(r"(20\d{2})[-_.]?(\d{2})(\d{2})[-_ ]?(\d{2})(\d{2})(\d{2})")


def guess_start_time(filename: str) -> "datetime | None":
    m = _TIME_RE.search(filename)
    if not m:
        return None
    try:
        return datetime(*(int(g) for g in m.groups()))
    except ValueError:
        return None


def probe(path: Path, ffprobe: str) -> dict:
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height,avg_frame_rate",
             "-show_entries", "format=duration", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=60,
        )
        info = json.loads(out.stdout)
        st = (info.get("streams") or [{}])[0]
        num, den = (st.get("avg_frame_rate", "0/1").split("/") + ["1"])[:2]
        fps = round(float(num) / float(den), 2) if float(den or 0) else 0.0
        return {
            "duration_seconds": round(float(info.get("format", {}).get("duration", 0)), 1),
            "width": st.get("width"), "height": st.get("height"), "fps": fps,
            "size_bytes": path.stat().st_size,
        }
    except Exception:
        return {"size_bytes": path.stat().st_size, "duration_seconds": 0}


def _upload_frame(api: str, video_id: str, index: int, frame_path: str) -> None:
    with open(frame_path, "rb") as fh:
        r = requests.post(
            f"{api}/videos/ingest/{video_id}/frame",
            data={"index": index},
            files={"file": (os.path.basename(frame_path), fh, "image/jpeg")},
            timeout=120,
        )
        r.raise_for_status()


def process_video(video_path: Path, args, api: str) -> int:
    name = video_path.name
    start = guess_start_time(name)
    if start is None:
        print(f"  跳过（文件名无法解析时间，应形如 video_20250908_222010）：{name}")
        return 0
    start += timedelta(seconds=args.time_offset)

    meta = probe(video_path, args.ffprobe)
    duration = float(meta.get("duration_seconds") or 0)

    init = requests.post(f"{api}/videos/ingest/init", json={
        "name": name, "start_time": start.isoformat(), "interval_seconds": args.interval,
        "camera_id": args.camera_id, **meta,
    }, timeout=60)
    init.raise_for_status()
    video_id = init.json()["video_id"]

    with tempfile.TemporaryDirectory() as tmp:
        frame_path = os.path.join(tmp, "frame.jpg")
        index = 0
        if duration > 0:
            # 快速跳转：-ss 在 -i 之前，直接跳到每帧位置，只读那一小段，不解码整段
            offset = 0.0
            while offset < duration:
                rc = subprocess.run(
                    [args.ffmpeg, "-y", "-ss", f"{offset:.3f}", "-i", str(video_path),
                     "-frames:v", "1", "-q:v", "2", frame_path],
                    capture_output=True, text=True, timeout=120,
                )
                if rc.returncode != 0 or not os.path.exists(frame_path):
                    break  # 到达视频末尾或读取失败，停止
                _upload_frame(api, video_id, index, frame_path)
                os.remove(frame_path)
                index += 1
                offset += args.interval
        else:
            # 拿不到时长则退回整段解码
            multi = os.path.join(tmp, "f_%05d.jpg")
            rc = subprocess.run(
                [args.ffmpeg, "-y", "-i", str(video_path),
                 "-vf", f"fps=1/{args.interval}", "-q:v", "2", multi],
                capture_output=True, text=True, timeout=1800,
            )
            if rc.returncode != 0:
                print(f"  ✗ {name}：ffmpeg 抽帧失败 — {rc.stderr[-200:]}")
                return 0
            for fp in sorted(Path(tmp).glob("f_*.jpg")):
                _upload_frame(api, video_id, index, str(fp))
                index += 1

        done = requests.post(f"{api}/videos/ingest/{video_id}/done", timeout=60).json()

    line = f"  ✓ {name}：上传 {done['frame_count']} 帧，起始 {start:%Y-%m-%d %H:%M:%S}"
    if args.screen:
        s = requests.post(f"{api}/videos/{video_id}/screen-frames", timeout=300).json()
        line += f"；筛查合格 {s['passed']}/{s['total']}"
    print(line)
    return done["frame_count"]


def main() -> None:
    p = argparse.ArgumentParser(description="矾花视频抽帧并上传到服务器（在视频所在机器运行）")
    p.add_argument("--video-dir", required=True, help="视频所在目录")
    p.add_argument("--server", required=True, help="服务器地址，如 http://10.113.244.132:5173")
    p.add_argument("--interval", type=float, default=300.0, help="抽帧间隔秒，默认 300")
    p.add_argument("--camera-id", default=None)
    p.add_argument("--time-offset", type=float, default=0.0, help="起始时间偏移秒（修正画面时钟差）")
    p.add_argument("--screen", action="store_true", help="上传后顺带质量筛查")
    p.add_argument("--force", action="store_true", help="已处理过的视频也重新抽（默认跳过）")
    p.add_argument("--ffmpeg", default="ffmpeg")
    p.add_argument("--ffprobe", default="ffprobe")
    args = p.parse_args()

    video_dir = Path(args.video_dir).expanduser()
    if not video_dir.is_dir():
        print(f"[错误] 目录不存在：{video_dir}")
        sys.exit(1)
    api = args.server.rstrip("/") + "/api/v1"
    try:
        requests.get(f"{api}/health", timeout=10).raise_for_status()
    except Exception as exc:
        print(f"[错误] 连不上服务器 {api}：{exc}\n请确认 --server 地址、服务器已启动、且在同一局域网。")
        sys.exit(1)

    # 已在服务器上处理过的视频（按文件名），用于跳过，支持中断后续传
    done_names: set = set()
    if not args.force:
        try:
            existing = requests.get(f"{api}/videos", timeout=30).json()
            done_names = {v["name"] for v in existing if v.get("frame_count", 0) > 0}
        except Exception:
            pass

    videos = sorted(v for v in video_dir.iterdir() if v.suffix.lower() in VIDEO_EXTS)
    if not videos:
        print(f"[提示] {video_dir} 下没有视频文件。")
        return
    print(f"发现 {len(videos)} 个视频，已处理 {len(done_names)} 个将跳过，开始抽帧并上传到 {args.server} …\n")
    total = 0
    skipped = 0
    for v in videos:
        if v.name in done_names and not args.force:
            skipped += 1
            continue
        try:
            total += process_video(v, args, api)
        except Exception as exc:  # noqa: BLE001 单个失败不中断整批
            print(f"  ✗ {v.name}：{exc}")
    print(f"\n完成：本次上传 {total} 帧，跳过已处理 {skipped} 个。"
          f"\n打开网页「数据中心 → 图像数据处理」即可查看（无需再传视频）。")


if __name__ == "__main__":
    main()
