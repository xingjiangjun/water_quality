"""Integration tests for the two-computer, offline frame transfer utility."""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
from http.server import ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import sqlite3
import threading
from types import SimpleNamespace
import urllib.error
import urllib.request

import pytest
from PIL import Image

from app.services import floc_bundle, video_service


ROOT = Path(__file__).resolve().parents[3]


def import_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


receiver = import_file("floc_frame_receiver", ROOT / "scripts/floc_frame_sync/receiver.py")
client = import_file("floc_frame_client", ROOT / "scripts/floc_frame_sync/client.py")
verifier = import_file("floc_frame_verifier", ROOT / "scripts/floc_frame_sync/verify_receiver.py")
exporter = import_file("floc_frame_exporter", ROOT / "scripts/floc_frame_sync/export_bundle.py")


@pytest.fixture(autouse=True)
def sufficient_test_disk(monkeypatch):
    # Transport tests must not depend on the developer machine's free space.
    # The explicit low-space test below exercises the real rejection threshold.
    monkeypatch.setattr(receiver.shutil, "disk_usage", lambda path: SimpleNamespace(
        total=20 * 1024**3, used=10 * 1024**3, free=10 * 1024**3,
    ))


def test_receiver_rejects_low_disk_without_saving_frame(receiver_server, monkeypatch):
    root, url = receiver_server
    monkeypatch.setattr(receiver.shutil, "disk_usage", lambda path: SimpleNamespace(
        total=20 * 1024**3, used=19 * 1024**3, free=1024**3,
    ))
    with pytest.raises(urllib.error.HTTPError) as exc:
        post(url, "9" * 32, metadata(), jpeg_bytes())
    assert exc.value.code == 507
    assert not list(root.rglob("*.jpg"))


@pytest.fixture
def receiver_server(tmp_path):
    root = tmp_path / "server"
    root.mkdir()
    server = ThreadingHTTPServer(("127.0.0.1", 0), receiver.make_handler(root))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield root, "http://127.0.0.1:%d" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def jpeg_bytes(marker=b"test"):
    return b"\xff\xd8" + marker + b"\xff\xd9"


def real_jpeg(tmp_path):
    path = tmp_path / "real.jpg"
    Image.new("RGB", (64, 48), (80, 110, 140)).save(path, quality=95)
    return path.read_bytes()


def metadata():
    captured = datetime(2025, 9, 17, 20, 35, 25, tzinfo=timezone(timedelta(hours=8)))
    return {
        "video_id": "video-generation-1",
        "source_video": "video_20250917_203525.mp4",
        "camera_id": "CAM01",
        "kind": "interval",
        "requested_offset_seconds": 0.0,
        "actual_offset_seconds": 0.0,
        "captured_at": captured.isoformat(timespec="milliseconds"),
        "water_time": (captured - timedelta(minutes=24)).isoformat(timespec="milliseconds"),
        "target_time": (captured + timedelta(minutes=24)).isoformat(timespec="milliseconds"),
        "time_source": "filename_start_plus_normalized_video_pts",
        "time_offset_seconds": 0.0,
        "processing_version": "field_v2",
        "watermark_added": False,
        "original_pixels_preserved": True,
    }


def mock_watcher(tmp_path, frame_metadata=None):
    folder = tmp_path / "client-cache"
    folder.mkdir()
    image = folder / "frame.jpg"
    image.write_bytes(jpeg_bytes())
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE videos(id TEXT PRIMARY KEY, folder TEXT, status TEXT, start TEXT);
        CREATE TABLE frames(video_id TEXT, offset REAL, file TEXT, metadata TEXT, kind TEXT, status TEXT,
                            PRIMARY KEY(video_id,offset));
    """)
    db.execute("INSERT INTO videos VALUES(?,?,?,?)", ("v1", str(folder), "done", "2025-09-17T20:35:25+08:00"))
    db.execute("INSERT INTO frames VALUES(?,?,?,?,?,?)", (
        "v1", 0.0, image.name, json.dumps(frame_metadata or metadata(), ensure_ascii=False), "interval", "done"
    ))
    db.commit()
    return SimpleNamespace(db=db), image


def test_health_and_idempotent_upload(receiver_server, tmp_path):
    root, url = receiver_server
    health = client.health(url)
    assert health["status"] == "ok"
    assert health["received_frames"] == 0

    watcher, original = mock_watcher(tmp_path)
    uploader = client.Uploader(watcher, url)
    try:
        assert uploader.upload_one()
        assert uploader.pending() == 0
        images = list((root / "images/2025-09-17").glob("*.jpg"))
        assert len(images) == 1
        assert images[0].read_bytes() == original.read_bytes()
        record = json.loads(images[0].with_suffix(".json").read_text(encoding="utf-8"))
        assert record["captured_at"] == "2025-09-17T20:35:25.000+08:00"
        assert record["source_video"] == "video_20250917_203525.mp4"
        assert record["time_offset_seconds"] == 0.0
        assert record["processing_version"] == "field_v2"
        assert record["watermark_added"] is False
        assert record["original_pixels_preserved"] is True

        # Simulate a client losing only its upload acknowledgement. The same
        # logical frame is accepted idempotently and not stored twice.
        watcher.db.execute("UPDATE uploads SET status='pending'")
        watcher.db.commit()
        assert uploader.upload_one()
        assert len(list((root / "images/2025-09-17").glob("*.jpg"))) == 1
        assert client.health(url)["received_frames"] == 1
        report = verifier.verify(root)
        assert report["ok"] is True
        assert report["frames"] == 1
    finally:
        watcher.db.close()


def post(url, upload_id, meta, body, digest=None):
    encoded = base64.urlsafe_b64encode(json.dumps(meta).encode()).decode().rstrip("=")
    req = urllib.request.Request(
        url + "/api/v1/frames/" + upload_id,
        data=body,
        headers={
            "Content-Type": "image/jpeg",
            "X-Content-SHA256": digest or hashlib.sha256(body).hexdigest(),
            "X-Frame-Metadata": encoded,
        },
        method="POST",
    )
    return urllib.request.urlopen(req, timeout=3)


def test_receiver_rejects_watermark_time_and_bad_digest(receiver_server):
    _, url = receiver_server
    bad = metadata()
    bad["time_source"] = "camera_watermark"
    with pytest.raises(urllib.error.HTTPError) as exc:
        post(url, "a" * 32, bad, jpeg_bytes())
    assert exc.value.code == 400
    with pytest.raises(urllib.error.HTTPError) as exc:
        post(url, "b" * 32, metadata(), jpeg_bytes(), digest="0" * 64)
    assert exc.value.code == 400


def test_receiver_detects_upload_id_conflict(receiver_server):
    _, url = receiver_server
    with post(url, "c" * 32, metadata(), jpeg_bytes(b"first")) as response:
        assert response.status == 201
    with pytest.raises(urllib.error.HTTPError) as exc:
        post(url, "c" * 32, metadata(), jpeg_bytes(b"different"))
    assert exc.value.code == 409


def test_verifier_detects_modified_image(receiver_server):
    root, url = receiver_server
    with post(url, "e" * 32, metadata(), jpeg_bytes(b"original")):
        pass
    image = next((root / "images/2025-09-17").glob("*.jpg"))
    image.write_bytes(jpeg_bytes(b"tampered"))
    report = verifier.verify(root)
    assert report["ok"] is False
    assert any("SHA-256" in error for error in report["errors"])


def test_config_has_only_three_user_values(tmp_path, monkeypatch):
    save = tmp_path / "photos"
    server_cfg = tmp_path / "server.json"
    server_cfg.write_text(json.dumps({"save_dir": str(save)}), encoding="utf-8")
    assert receiver.load_config(server_cfg)["save_dir"] == save

    videos = tmp_path / "videos"
    videos.mkdir()
    client_cfg = tmp_path / "client.json"
    client_cfg.write_text(json.dumps({
        "video_dir": str(videos), "server_url": "10.1.2.3:8765"
    }), encoding="utf-8")
    monkeypatch.setattr(client, "executable", lambda base, name: name)
    fake_extractor = SimpleNamespace(DEFAULTS={})
    loaded = client.load_config(client_cfg, fake_extractor)
    assert loaded["server_url"] == "http://10.1.2.3:8765"
    assert loaded["extractor"]["video_dir"] == videos
    assert loaded["extractor"]["interval_seconds"] == 300
    assert loaded["extractor"]["time_offset_seconds"] == 0

    client_cfg.write_text(json.dumps({
        "video_dir": str(videos), "server_url": "http://x:8765", "camera": "extra"
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="只能包含"):
        client.load_config(client_cfg, fake_extractor)


def test_receiver_uses_filename_time_across_midnight(tmp_path):
    root = tmp_path / "server"
    root.mkdir()
    meta = metadata()
    meta["captured_at"] = "2025-09-18T00:00:02.600+08:00"
    body = jpeg_bytes()
    result, duplicate = receiver.receive_frame(
        root, "d" * 32, hashlib.sha256(body).hexdigest(), receiver.decode_metadata(
            base64.urlsafe_b64encode(json.dumps(meta).encode()).decode().rstrip("=")
        ), body
    )
    assert not duplicate
    assert result["file"].startswith("images/2025-09-18/CAM01_20250918_000002_600_")


def test_incremental_offline_export_and_current_system_import(tmp_path, monkeypatch):
    receiver_root = tmp_path / "receiver"
    receiver_root.mkdir()
    body = real_jpeg(tmp_path)
    meta = metadata()
    upload_id = "f" * 32
    receiver.receive_frame(
        receiver_root, upload_id, hashlib.sha256(body).hexdigest(), meta, body
    )

    exported = exporter.export_bundle(receiver_root)
    assert exported["status"] == "created"
    assert exported["frame_count"] == 1
    bundle = Path(exported["file"])
    assert bundle.is_file()
    assert Path(exported["sha256_file"]).is_file()
    assert exporter.export_bundle(receiver_root)["status"] == "empty"

    storage = tmp_path / "platform"
    frames_dir = storage / "floc_frames"
    video_dir = storage / "floc_videos"
    monkeypatch.setattr(video_service, "FRAMES_DIR", frames_dir)
    monkeypatch.setattr(video_service, "VIDEO_DIR", video_dir)
    monkeypatch.setattr(video_service, "REGISTRY_PATH", video_dir / "videos.json")
    monkeypatch.setattr(floc_bundle, "IMPORT_LOG", frames_dir / ".offline_imports.json")

    report = floc_bundle.import_bundle(bundle)
    assert report["imported"] == 1
    assert report["skipped_duplicates"] == 0
    registry = json.loads((video_dir / "videos.json").read_text())
    entry = next(iter(registry.values()))
    assert entry["source"] == "offline_frame_bundle"
    assert entry["original_video_available"] is False
    frames = video_service.list_frames(entry["video_id"])
    assert len(frames) == 1
    assert frames[0]["upload_id"] == upload_id
    assert frames[0]["time_source"] == "filename_start_plus_normalized_video_pts"
    imported_image = frames_dir / entry["video_id"] / frames[0]["file_name"]
    assert imported_image.read_bytes() == body
    assert video_service.frame_file_path(entry["video_id"], frames[0]["file_name"]) == imported_image

    duplicate = floc_bundle.import_bundle(bundle)
    assert duplicate["imported"] == 0
    assert duplicate["skipped_duplicates"] == 1
    assert len(video_service.list_frames(entry["video_id"])) == 1
