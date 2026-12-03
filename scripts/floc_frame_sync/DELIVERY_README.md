# 矾花视频抽帧工具交付说明

本交付包包含两个独立安装包，请不要把它们解压到同一目录。

## 1. Windows 7 视频电脑

解压 `floc_frame_client_win7_complete.zip`，用记事本打开解压后的
`floc_frame_client/client_config.json`，修改并保存以下两个值（不要修改程序源码）：

```json
{
  "video_dir": "D:/FlocVideos",
  "server_url": "http://照片服务器内网IP:8765"
}
```

依次运行 `check_client.bat` 和 `start_client.bat`。

## 2. Windows 10 照片服务器

解压 `floc_frame_receiver_win10_complete.zip`，用记事本打开解压后的
`floc_frame_receiver/server_config.json`，修改并保存以下值：

```json
{
  "save_dir": "D:/FlocFrames"
}
```

依次运行 `check_receiver.bat`、`open_receiver_firewall.bat`（管理员运行一次）和 `start_receiver.bat`。

收到至少一个小时照片后运行 `verify_receiver.bat`。需要把数据带回时运行 `export_receiver.bat`，然后将 `exports` 目录下同名的 `.zip` 和 `.zip.sha256` 两个文件一起复制。

程序不会修改、移动或删除水厂原视频，也不会给新图片增加水印。

详细操作、目录结构和排错方法见 `README.md`。`SHA256SUMS.txt` 用于核对两个完整安装包在传输后是否损坏。
