# 矾花视频自动抽帧与内网上传（现场版）

## 固定流程

```text
Windows 7 SP1 64位视频电脑
  监控本地视频目录
  等待一小时视频写入完成
  按文件名开始时间 + 实际帧偏移抽帧
  只上传 JPG 和时间元数据
              ↓ 厂内局域网 HTTP 8765
Windows 10 64位服务器
  接收并校验图片
  按日期保存图片和 JSON 元数据
```

不传输整段视频，不识别或使用画面左上角水印，不修改、不移动、不删除源视频。没有认证功能，只能部署在受控厂内网，接收端口不要映射到公网。

## 现场只填写三个值

视频电脑的 `client_config.json`：

```json
{
  "video_dir": "D:/FlocVideos",
  "server_url": "http://服务器内网IP:8765"
}
```

服务器的 `server_config.json`：

```json
{
  "save_dir": "D:/FlocFrames"
}
```

配置文件不得增加其他字段。路径建议使用 `/`，不要把视频目录配置成抽帧缓存或照片保存目录。

## 默认规则

- 单相机，固定编号 `CAM01`。
- 支持 mp4、avi、mov、mkv、ts、m4v；名称必须含 `YYYYMMDD_HHMMSS`。
- 示例 `video_20250917_203525.mp4` 的开始时间固定解释为北京时间 `2025-09-17 20:35:25`。
- 每300秒抽一张，并优先额外抽取距视频结尾约2秒的一张。
- 文件大小和修改时间稳定60秒后才检查；只处理 `3600±120` 秒的视频。
- 每10秒扫描视频目录及子目录；失败60秒后重试。
- 以实际解码帧时间计算照片时间，不用请求位置冒充实际位置。
- 客户端保留断点状态和已抽照片缓存；服务器确认接收后才记录上传完成。
- 同一图片重复上传时服务器去重，不产生第二份。
- 客户端缓存磁盘少于2 GB时暂停；服务器照片盘少于2 GB时拒绝新图片。
- 原视频始终由水厂管理，本程序没有删除原视频的代码路径。

## 离线运行环境与交付包

优先使用 `dist/` 下名称带 `complete` 的完整包：

- `floc_frame_client_win7_complete.zip`：交给Windows 7视频电脑，已经包含Python、FFmpeg和FFprobe。
- `floc_frame_receiver_win10_complete.zip`：交给Windows 10服务器，已经包含Python。

名称带 `source` 的小包只有源码和空运行目录，不能直接带到无外网现场运行。

完整包使用的离线组件：

1. Windows 7客户端使用Python 3.8.10 64位嵌入式运行目录。Python 3.9及以上不支持Windows 7。
2. Windows 7客户端使用Gyan FFmpeg 7.0 full build中的 `ffmpeg.exe` 和 `ffprobe.exe`。该构建仍须在现场实机验证。
3. Windows 10服务器使用同一套Python 3.8.10 64位运行目录；接收端不需要FFmpeg。
4. 来源、许可证和下载文件摘要见 `THIRD_PARTY.md`。

不要从完整包中单独复制 `python.exe`，运行时目录中的文件必须保持完整。

## 部署顺序

### 1. Windows 10服务器

1. 把完整工具目录复制到服务器。
2. 修改 `server_config.json` 中的照片保存目录。
3. 双击 `check_receiver.bat`，看到“检查通过”。
4. 右键以管理员身份运行一次 `open_receiver_firewall.bat`。它只为域/专用网络开放 TCP 8765。
5. 双击 `start_receiver.bat`，窗口保持运行。
6. 在服务器浏览器访问 `http://127.0.0.1:8765/api/v1/health`，应显示 `status: ok`。
7. 收到至少一小时照片后，双击 `verify_receiver.bat`；显示“图片链路验收通过”才算本次试运行合格。

### 2. Windows 7视频电脑

1. 把客户端工具、完整 `runtime/`、`bin/` 复制到视频电脑。
2. 修改 `client_config.json` 的视频目录和服务器内网地址。
3. 先在浏览器打开 `http://服务器内网IP:8765/api/v1/health`。
4. 双击 `check_client.bat`，确认视频目录、FFmpeg和服务器全部正常。
5. 双击 `start_client.bat`，窗口保持运行。

第一阶段先人工启动并连续观察。确认现场稳定后再创建计划任务开机启动，避免在未经验证时把错误配置固化成无人值守任务。

## 输出与排错

客户端程序目录下自动创建：

```text
client_data/
  client.log
  state.sqlite3
  YYYY-MM-DD/...
```

服务器照片目录：

```text
D:/FlocFrames/
  receiver.log
  receiver.sqlite3
  images/
    2025-09-17/
      CAM01_20250917_203525_000_abcdefgh.jpg
      CAM01_20250917_203525_000_abcdefgh.json
```

JSON保存源视频名称、请求偏移、实际偏移、拍摄时间、水质对应时间、目标出水时间、接收时间和SHA-256摘要。`+08:00`表示北京时间。

出现问题先保留并带回：客户端 `client.log`、服务器 `receiver.log`、相应 JSON 和一段原视频。不要删除两个 SQLite 状态文件；程序重启后依靠它们续传和去重。

`verify_receiver.bat` 是只读检查，不会修改照片。它会核验数据库登记、JPEG 完整性、SHA-256、同名 JSON、文件名时间、文件名+PTS 时间来源、无新增水印、重复拍摄时间和未登记图片。

## 无网络环境的数据带回流程

现场图片积累一段时间后，在 Windows 10 照片服务器双击 `export_receiver.bat`。程序只导出此前尚未导出的图片，在照片保存目录的 `exports/` 下生成两个文件：

```text
floc_bundle_20261029T120000_xxxxxxxx.zip
floc_bundle_20261029T120000_xxxxxxxx.zip.sha256
```

请把这两个文件一起复制到 U 盘或移动硬盘。原始图片仍保留在现场，导出不会删除或修改图片。再次双击时只打包上次导出后新增的图片；如没有新增图片会明确提示。

把两个文件复制回当前 Linux 服务器后，在项目 `backend/` 目录运行：

```bash
.venv/bin/python scripts/import_floc_bundle.py /实际路径/floc_bundle_xxx.zip
```

导入程序会先校验同名 `.sha256`、ZIP结构、每张图片摘要、JSON时间和重复记录，随后把图片登记到当前图片中心并自动完成质量筛查。同一个数据包可以安全重复执行，已导入图片不会产生第二份。

## 尚未自动执行的操作

- 不自动创建开机任务。
- 不自动删除源视频、客户端缓存或服务器照片。
- 不直接触发投药、报警或模型推理。
- 第一阶段完成照片链路和数据沉淀，确认稳定后再接入平台影子运行流程。
