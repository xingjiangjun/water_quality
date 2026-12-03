"""Explicit opt-in local API probe. All events are tagged simulation, never real."""
import argparse
import json
import random
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlparse

from PIL import Image


def main():
    parser = argparse.ArgumentParser(description="导入独立模拟流，验证持久化影子队列；不评价模型准确率")
    parser.add_argument("--api", required=True, help="本机后端，例如 http://127.0.0.1:8000")
    parser.add_argument("--minutes", type=int, default=90)
    parser.add_argument("--interval-seconds", type=float, default=0, help="0 为快速导入；60 为每分钟发一条")
    args = parser.parse_args()
    if urlparse(args.api).hostname not in {"localhost", "127.0.0.1", "::1"}:
        parser.error("验证脚本只允许本机 API，避免误向外部系统发送数据")
    if not 60 <= args.minutes <= 1440 or not 0 <= args.interval_seconds <= 60:
        parser.error("minutes 范围 60..1440，interval-seconds 范围 0..60")
    backend = Path(__file__).resolve().parents[1]
    run_id = "probe-" + uuid.uuid4().hex[:12]
    folder = backend / "storage" / "uploads" / run_id
    folder.mkdir(parents=True, exist_ok=False)
    path = folder / "synthetic-floc.jpg"
    rng = random.Random(17)
    Image.frombytes("L", (320, 240), bytes(rng.randrange(60, 170) for _ in range(320*240))).convert("RGB").save(path)
    start = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=args.minutes)
    sent = 0

    def post(kind, instant, **extra):
        nonlocal sent
        payload = {"kind": kind, "mode": "simulation", "run_id": run_id, "stream_id": "probe",
                   "source": "shadow_probe", "event_time": instant.isoformat(), **extra}
        request = Request(args.api.rstrip("/") + "/api/v1/shadow/events", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=30) as response:
            response.read()
        sent += 1

    print(f"模拟范围：simulation:probe:{run_id}；不会触发真实报警；照片为合成测试纹理。", flush=True)
    for minute in range(args.minutes):
        instant = start + timedelta(minutes=minute)
        # Send current output first so a same-minute water model can use it.
        post("effluent", instant, values={"value": .22})
        post("water", instant, values={"raw_turbidity": 3.0, "raw_temperature": 20.0, "raw_ph": 7.2,
                                       "flow_rate_m3h": 1600.0, "pac_pump_rate_dm3_min": 4.0})
        if minute >= 24 and instant.minute % 5 == 0:
            post("image", instant, image_path=str(path), camera_id="CAM01", raw_payload={"synthetic_image": True})
        if args.interval_seconds and minute < args.minutes-1:
            time.sleep(args.interval_seconds)
    print(f"已发送 {sent} 个事件。打开 系统设置 → 采集与任务 → 模拟测试，按范围 {run_id} 查看。", flush=True)
    print("输入不足或模型不可用也属于有效的流程诊断结果；脚本不改变激活模型。")


if __name__ == "__main__":
    main()
