"""矾花视频批量抽帧脚本（本地处理，免上传）。

直接指向硬盘上的视频目录批量抽帧，帧与元数据落进后端存储
（storage/floc_frames），网页「数据中心 → 图像数据处理」立即可见——
全程不需要通过浏览器上传 GB 级视频，也不需要逐个删除。

复用 video_service 的抽帧逻辑，与网页流程完全一致：
文件名解析起始时间、画面右下角烧录时间戳、每帧分配 τ 与 τ+24min 标签时刻。

视频文件名需形如 video_20250908_222010（2025-09-08 22:20:10 开始）。

用法（在 backend 目录下执行）：
    .venv/bin/python scripts/extract_frames.py --video-dir /挂载点/floc_videos
    .venv/bin/python scripts/extract_frames.py --video-dir /mnt/disk/floc \
        --interval 300 --camera-id CAM-01 --time-offset -59 --screen

参数：
    --video-dir    视频所在目录（可为挂载的硬盘路径）
    --interval     抽帧间隔秒数，默认 300（5 分钟）
    --camera-id    相机编号
    --time-offset  起始时间偏移秒，修正相机 OSD 时钟与文件名时间差（如 -59）
    --screen       抽帧后顺带做质量筛查
    --force        已抽过帧的视频也重新抽
"""

import argparse
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
os.chdir(_BACKEND_ROOT)  # 让 storage/ 相对路径正确解析
sys.path.insert(0, str(_BACKEND_ROOT))

from app.services import video_service  # noqa: E402

VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv"}


def main() -> None:
    parser = argparse.ArgumentParser(description="矾花视频批量抽帧（本地处理，免上传）")
    parser.add_argument("--video-dir", required=True, help="视频所在目录（可为挂载硬盘路径）")
    parser.add_argument("--interval", type=float, default=300.0, help="抽帧间隔秒，默认 300")
    parser.add_argument("--camera-id", default=None, help="相机编号")
    parser.add_argument("--time-offset", type=float, default=0.0, help="起始时间偏移秒（修正 OSD 时钟差）")
    parser.add_argument("--screen", action="store_true", help="抽帧后顺带做质量筛查")
    parser.add_argument("--force", action="store_true", help="已抽过帧的视频也重抽")
    args = parser.parse_args()

    video_dir = Path(args.video_dir).expanduser()
    if not video_dir.is_dir():
        print(f"[错误] 目录不存在：{video_dir}")
        sys.exit(1)

    videos = sorted(p for p in video_dir.iterdir() if p.suffix.lower() in VIDEO_EXTS)
    if not videos:
        print(f"[提示] {video_dir} 下没有找到视频文件（支持 {'/'.join(sorted(VIDEO_EXTS))}）")
        return

    # 已注册视频按解析后的绝对路径索引（统一相对/绝对路径），用于跳过/复用
    existing: dict[str, dict] = {}
    for e in video_service.list_videos():
        try:
            existing[str(Path(e["path"]).resolve())] = e
        except OSError:
            continue

    print(f"发现 {len(videos)} 个视频，开始批量抽帧（间隔 {args.interval:.0f}s）…\n")
    total_frames = 0
    processed = 0
    skipped = 0

    for video_path in videos:
        abspath = str(video_path.resolve())
        name = video_path.name

        entry = existing.get(abspath)
        if entry and entry.get("frame_count", 0) > 0 and not args.force:
            print(f"  跳过（已抽 {entry['frame_count']} 帧）：{name}")
            skipped += 1
            continue

        guessed = video_service.guess_start_time(name)
        if not guessed:
            print(f"  跳过（文件名无法解析起始时间，请按 video_YYYYMMDD_HHMMSS 命名）：{name}")
            skipped += 1
            continue
        start_time = datetime.fromisoformat(guessed) + timedelta(seconds=args.time_offset)

        try:
            if entry is None:
                entry = video_service._register(video_path.resolve(), name, source="script")
            result = video_service.extract_frames(
                video_id=entry["video_id"],
                start_time=start_time,
                interval_seconds=args.interval,
                camera_id=args.camera_id,
            )
            line = f"  ✓ {name}：抽 {result['frame_count']} 帧，起始 {start_time:%Y-%m-%d %H:%M:%S}"
            if args.screen:
                s = video_service.screen_frames(entry["video_id"])
                labels = "、".join(f"{k}{v}" for k, v in s["label_counts"].items())
                line += f"；筛查合格 {s['passed']}/{s['total']}（{labels}）"
            print(line)
            total_frames += result["frame_count"]
            processed += 1
        except Exception as exc:  # noqa: BLE001 单个视频失败不中断整批
            print(f"  ✗ {name}：处理失败 — {exc}")

    print(f"\n完成：处理 {processed} 个视频，跳过 {skipped} 个，共抽 {total_frames} 帧。")
    print("打开网页「数据中心 → 图像数据处理」即可查看与筛查（无需上传）。")


if __name__ == "__main__":
    main()
