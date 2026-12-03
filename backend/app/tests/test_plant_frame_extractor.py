"""Standalone offline utility tests: no backend, models or network needed."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import time

import pytest

SPEC = importlib.util.spec_from_file_location(
    "plant_frame_extractor", Path(__file__).resolve().parents[3] / "scripts" / "plant_frame_extractor.py"
)
extractor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(extractor)


def config(tmp_path):
    source = tmp_path / "videos"
    output = tmp_path / "frames"
    source.mkdir()
    output.mkdir()
    return {**extractor.DEFAULTS, "video_dir": source, "output_dir": output,
            "ffmpeg": shutil.which("ffmpeg"), "ffprobe": shutil.which("ffprobe"),
            "interval_seconds": 1, "tail_margin_seconds": .4,
            "stable_seconds": .001, "poll_seconds": .001,
            "expected_duration_seconds": 0, "min_free_gb": 0}


@pytest.fixture
def cfg(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg/FFprobe required for local video integration tests")
    return config(tmp_path)


def make_video(cfg, ext="mp4", duration=4):
    path = cfg["video_dir"] / f"video_20250912_235959.{ext}"
    subprocess.run([cfg["ffmpeg"], "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                    "-i", "testsrc2=size=160x120:rate=5", "-t", str(duration),
                    "-c:v", "mpeg2video" if ext == "ts" else "mpeg4", str(path)], check=True, timeout=30)
    return path


def register(watcher):
    watcher.scan()
    time.sleep(.01)
    watcher.scan()


def drain(watcher):
    for _ in range(30):
        if not watcher.work_one():
            break
    assert not watcher.incomplete(), watcher.summary()


def test_filename_beijing():
    assert extractor.parse_start("video_20250912_202911.mp4").isoformat() == "2025-09-12T20:29:11+08:00"
    with pytest.raises(ValueError):
        extractor.parse_start("video_20251312_202911.mp4")
    with pytest.raises(ValueError):
        extractor.parse_start("no_capture_time.mp4")


def test_offsets_tail_first_and_actual_duration():
    plan = extractor.planned_offsets(3599.3, 300, 2)
    assert plan[0] == ("latest", 3597.3)
    assert len(plan) == 13
    assert plan[-1] == ("interval", 3300)
    assert extractor.planned_offsets(3601.3, 300, 2)[-1] == ("interval", 3600)
    assert extractor.planned_offsets(1, 300, 2) == [("latest", 0)]


@pytest.mark.parametrize("ext", ["mp4", "ts"])
def test_actual_pts_and_nonzero_container_start(cfg, ext):
    path = make_video(cfg, ext, duration=30)
    assert extractor.probe(path, cfg)["duration_seconds"] == pytest.approx(30)
    for requested, expected in [(0, 0), (1.3, 1.4), (14.3, 14.4), (29.6, 29.6)]:
        actual = extractor.extract_one(path, requested, cfg["output_dir"] / f"{requested}.jpg", cfg)
        assert actual == pytest.approx(expected, abs=.001)


def test_watch_resume_manifest_and_missing_image(cfg):
    path = make_video(cfg)
    original = path.read_bytes()
    watcher = extractor.Watcher(cfg)
    try:
        watcher.scan()
        assert watcher.incomplete()  # first scan must not process a writing file
        assert watcher.db.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 0
        time.sleep(.01)
        watcher.scan()
        assert watcher.work_one()  # latest before interval frames
        first = watcher.db.execute("SELECT * FROM frames WHERE status='done'").fetchone()
        assert first["kind"] == "latest"
        metadata = json.loads(first["metadata"])
        assert metadata["captured_at"] == "2025-09-13T00:00:02.600+08:00"
        assert metadata["water_time"] == "2025-09-12T23:36:02.600+08:00"
        assert metadata["target_time"] == "2025-09-13T00:24:02.600+08:00"
        assert metadata["lead_seconds"] < 0
        drain(watcher)
        folder = Path(watcher.db.execute("SELECT folder FROM videos").fetchone()[0])
        images = {p.name: p.stat().st_mtime_ns for p in folder.glob("*.jpg")}
        assert len(images) == 5
        assert len(json.loads((folder / "manifest.json").read_text())["frames"]) == 5
    finally:
        watcher.db.close()
    # Rebuild manifest from committed state after an interrupted manifest write.
    (folder / "manifest.json").unlink()
    watcher = extractor.Watcher(cfg)
    try:
        register(watcher)
        assert not watcher.work_one()
        assert images == {p.name: p.stat().st_mtime_ns for p in folder.glob("*.jpg")}
        assert (folder / "manifest.json").exists()
    finally:
        watcher.db.close()
    missing = next(folder.glob("*.jpg"))
    missing.unlink()
    watcher = extractor.Watcher(cfg)
    try:
        drain(watcher)
        assert missing.exists()
        assert path.read_bytes() == original
    finally:
        watcher.db.close()


def test_changed_file_waits_and_keeps_prior_outputs(cfg):
    path = make_video(cfg)
    watcher = extractor.Watcher(cfg)
    try:
        register(watcher)
        assert watcher.work_one()
        folder = Path(watcher.db.execute("SELECT folder FROM videos").fetchone()[0])
        with path.open("ab") as handle:
            handle.write(b"\0")
        watcher.scan()
        watcher.work_one()
        assert watcher.db.execute("SELECT status FROM videos").fetchone()[0] == "source_changed"
        assert len(list(folder.glob("*.jpg"))) == 1
        time.sleep(.01)
        watcher.scan()
        assert watcher.db.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 2
        drain(watcher)
    finally:
        watcher.db.close()


def test_bad_video_or_duration_not_registered(cfg):
    path = make_video(cfg)
    cfg["expected_duration_seconds"] = 3600
    watcher = extractor.Watcher(cfg)
    try:
        register(watcher)
        assert watcher.incomplete()
        assert not watcher.work_one()
        assert str(path.resolve()) in watcher.retry_at
        assert watcher.db.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 0
    finally:
        watcher.db.close()


def test_reject_nested_output_and_invalid_settings(tmp_path):
    cfg = config(tmp_path)
    cfg = {key: str(value) if isinstance(value, Path) else value for key, value in cfg.items()}
    cfg["output_dir"] = str(Path(cfg["video_dir"]) / "frames")
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(cfg))
    with pytest.raises(ValueError, match="不能互相包含"):
        extractor.load_config(config_path)


def test_settings_change_does_not_run_stale_jobs(cfg):
    make_video(cfg)
    watcher = extractor.Watcher(cfg)
    register(watcher)
    watcher.db.close()
    cfg["camera_id"] = "CAM02"
    watcher = extractor.Watcher(cfg)
    try:
        assert not watcher.work_one()
        register(watcher)
        drain(watcher)
        rows = watcher.db.execute("SELECT metadata FROM frames WHERE status='done'").fetchall()
        assert all(json.loads(row[0])["camera_id"] == "CAM02" for row in rows)
    finally:
        watcher.db.close()


def test_failed_frame_retries_without_losing_other_frames(cfg, monkeypatch):
    make_video(cfg)
    watcher = extractor.Watcher(cfg)
    real_extract = extractor.extract_one
    try:
        register(watcher)
        def failed(*args):
            raise ValueError("decoder temporarily unavailable")
        monkeypatch.setattr(extractor, "extract_one", failed)
        assert watcher.work_one()
        failed_row = watcher.db.execute("SELECT * FROM frames WHERE error IS NOT NULL").fetchone()
        assert failed_row["status"] == "pending"
        monkeypatch.setattr(extractor, "extract_one", real_extract)
        watcher.retry_at[(failed_row["video_id"], failed_row["offset"])] = 0
        drain(watcher)
        assert not watcher.retry_at
    finally:
        watcher.db.close()


def test_output_lock_rejects_duplicate_process(tmp_path):
    with extractor.output_lock(tmp_path):
        with pytest.raises(ValueError, match="已经有抽帧程序"):
            with extractor.output_lock(tmp_path):
                pass
