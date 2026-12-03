"""Build source and complete offline bundles with verified vendor archives."""
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
DIST = HERE / "dist"


def build(name, files, empty_dirs):
    DIST.mkdir(exist_ok=True)
    target = DIST / name
    with ZipFile(str(target), "w", ZIP_DEFLATED) as archive:
        for source, destination in files:
            archive.write(str(source), destination)
        for folder in empty_dirs:
            archive.writestr(folder.rstrip("/") + "/", b"")
    with ZipFile(str(target)) as archive:
        failed = archive.testzip()
        if failed:
            raise RuntimeError("压缩包校验失败：%s" % failed)
    print("%s (%d bytes)" % (target, target.stat().st_size))


def add_file(archive, source, destination):
    archive.write(str(source), destination)


def add_python_runtime(archive, vendor_zip, root):
    with ZipFile(str(vendor_zip)) as source:
        for info in source.infolist():
            if not info.is_dir():
                archive.writestr(root + "/runtime/" + Path(info.filename).name, source.read(info))


def add_ffmpeg_runtime(archive, vendor_zip, root):
    wanted = {
        "ffmpeg-7.0-full_build/bin/ffmpeg.exe": "bin/ffmpeg.exe",
        "ffmpeg-7.0-full_build/bin/ffprobe.exe": "bin/ffprobe.exe",
        "ffmpeg-7.0-full_build/LICENSE": "bin/LICENSE",
        "ffmpeg-7.0-full_build/README.txt": "bin/README.txt",
    }
    with ZipFile(str(vendor_zip)) as source:
        for source_name, target_name in wanted.items():
            archive.writestr(root + "/" + target_name, source.read(source_name))


def digest(path, algorithm):
    value = hashlib.new(algorithm)
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                return value.hexdigest()
            value.update(chunk)


def build_complete():
    vendor = HERE / "vendor"
    python_zip = vendor / "python-3.8.10-embed-amd64.zip"
    ffmpeg_zip = vendor / "ffmpeg-7.0-full_build.zip"
    if digest(python_zip, "md5") != "3acb1d7d9bde5a79f840167b166bb633":
        raise RuntimeError("Python离线包校验失败")
    if digest(ffmpeg_zip, "sha256") != "a162d801bc2a7859e64bda8146d336be33243556b43bacfbe84749cd06a31417":
        raise RuntimeError("FFmpeg离线包校验失败")

    client_target = DIST / "floc_frame_client_win7_complete.zip"
    with ZipFile(str(client_target), "w", ZIP_DEFLATED, allowZip64=True) as archive:
        root = "floc_frame_client"
        for source in ("client.py", "client_config.json", "start_client.bat", "check_client.bat", "README.md", "THIRD_PARTY.md"):
            add_file(archive, HERE / source, root + "/" + source)
        add_file(archive, SCRIPTS / "plant_frame_extractor.py", root + "/plant_frame_extractor.py")
        add_python_runtime(archive, python_zip, root)
        add_ffmpeg_runtime(archive, ffmpeg_zip, root)
    with ZipFile(str(client_target)) as archive:
        if archive.testzip():
            raise RuntimeError("客户端完整包校验失败")
    print("%s (%d bytes)" % (client_target, client_target.stat().st_size))

    receiver_target = DIST / "floc_frame_receiver_win10_complete.zip"
    with ZipFile(str(receiver_target), "w", ZIP_DEFLATED, allowZip64=True) as archive:
        root = "floc_frame_receiver"
        for source in ("receiver.py", "verify_receiver.py", "export_bundle.py", "server_config.json", "start_receiver.bat", "check_receiver.bat", "verify_receiver.bat", "export_receiver.bat",
                       "open_receiver_firewall.bat", "README.md", "THIRD_PARTY.md"):
            add_file(archive, HERE / source, root + "/" + source)
        add_python_runtime(archive, python_zip, root)
    with ZipFile(str(receiver_target)) as archive:
        if archive.testzip():
            raise RuntimeError("接收端完整包校验失败")
    print("%s (%d bytes)" % (receiver_target, receiver_target.stat().st_size))


build(
    "floc_frame_client_win7_source.zip",
    [
        (HERE / "client.py", "floc_frame_client/client.py"),
        (SCRIPTS / "plant_frame_extractor.py", "floc_frame_client/plant_frame_extractor.py"),
        (HERE / "client_config.json", "floc_frame_client/client_config.json"),
        (HERE / "start_client.bat", "floc_frame_client/start_client.bat"),
        (HERE / "check_client.bat", "floc_frame_client/check_client.bat"),
        (HERE / "README.md", "floc_frame_client/README.md"),
        (HERE / "THIRD_PARTY.md", "floc_frame_client/THIRD_PARTY.md"),
    ],
    ["floc_frame_client/runtime", "floc_frame_client/bin"],
)

build(
    "floc_frame_receiver_win10_source.zip",
    [
        (HERE / "receiver.py", "floc_frame_receiver/receiver.py"),
        (HERE / "verify_receiver.py", "floc_frame_receiver/verify_receiver.py"),
        (HERE / "export_bundle.py", "floc_frame_receiver/export_bundle.py"),
        (HERE / "server_config.json", "floc_frame_receiver/server_config.json"),
        (HERE / "start_receiver.bat", "floc_frame_receiver/start_receiver.bat"),
        (HERE / "check_receiver.bat", "floc_frame_receiver/check_receiver.bat"),
        (HERE / "verify_receiver.bat", "floc_frame_receiver/verify_receiver.bat"),
        (HERE / "export_receiver.bat", "floc_frame_receiver/export_receiver.bat"),
        (HERE / "open_receiver_firewall.bat", "floc_frame_receiver/open_receiver_firewall.bat"),
        (HERE / "README.md", "floc_frame_receiver/README.md"),
        (HERE / "THIRD_PARTY.md", "floc_frame_receiver/THIRD_PARTY.md"),
    ],
    ["floc_frame_receiver/runtime"],
)

build_complete()

component_names = [
    "floc_frame_client_win7_source.zip",
    "floc_frame_receiver_win10_source.zip",
    "floc_frame_client_win7_complete.zip",
    "floc_frame_receiver_win10_complete.zip",
]
archives = [DIST / name for name in component_names]
(DIST / "SHA256SUMS.txt").write_text(
    "".join("%s  %s\n" % (digest(path, "sha256"), path.name) for path in archives),
    encoding="ascii",
)
print(DIST / "SHA256SUMS.txt")

# One file for field delivery. Nested complete ZIPs are already compressed, so
# store them without recompression to keep building fast and byte-identical.
delivery = DIST / "floc_frame_offline_delivery_20261030.zip"
with ZipFile(str(delivery), "w", allowZip64=True) as archive:
    for name in ("floc_frame_client_win7_complete.zip", "floc_frame_receiver_win10_complete.zip"):
        archive.write(str(DIST / name), name)
    archive.write(str(HERE / "DELIVERY_README.md"), "交付说明.md")
    archive.write(str(HERE / "README.md"), "README.md")
    archive.write(str(DIST / "SHA256SUMS.txt"), "SHA256SUMS.txt")
with ZipFile(str(delivery)) as archive:
    failed = archive.testzip()
    if failed:
        raise RuntimeError("统一交付包校验失败：%s" % failed)
(DIST / "DELIVERY_SHA256.txt").write_text(
    "%s  %s\n" % (digest(delivery, "sha256"), delivery.name), encoding="ascii"
)
print("%s (%d bytes)" % (delivery, delivery.stat().st_size))
print(DIST / "DELIVERY_SHA256.txt")
