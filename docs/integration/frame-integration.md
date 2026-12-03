# 抽帧程序与整体平台衔接

## 已有程序和部署

Win7 SP1 64位视频电脑运行 `scripts/floc_frame_sync/client.py`，本地读取小时视频并抽帧；Win10服务器运行 `receiver.py`，默认端口8765。接收服务与算法后端8000是两个服务，`/api/v1/frames/{upload_id}` 当前不在算法后端 OpenAPI 中。

现场只修改：

- 客户端根目录 `client_config.json`：`video_dir` 和 `server_url`，例 `http://照片服务器IP:8765`。
- 接收端根目录 `server_config.json`：`save_dir`，例 `D:/FlocFrames`。

单相机内部固定CAM01。程序不删除源视频，不上传整小时视频。现有完整离线包、启动和导出说明见 [抽帧 README](../../scripts/floc_frame_sync/README.md)。Windows实机兼容、持续运行和开机恢复仍需现场验收，不能由Linux测试代替。

每300秒抽一张，并优先额外抽取视频结束前约2秒的图片。视频须稳定60秒、时长在3600±120秒；每10秒扫描，失败重试。图片时间采用文件名开始时间加归一化后的实际解码帧偏移，不用不准确的画面水印，不另外叠加新水印。

## 当前上传协议

`POST http://接收主机:8765/api/v1/frames/{upload_id}`

| 部位 | 内容 |
| --- | --- |
| 路径 upload_id | 客户端计算 `SHA256(source_video + "\u007c" + captured_at + "\u007c" + kind)` 前32位十六进制 |
| Content-Type | image/jpeg |
| Content-Length | 图片字节数，当前接收上限20 MB |
| X-Content-SHA256 | JPEG实际字节的SHA256，64位十六进制 |
| X-Frame-Metadata | UTF-8 JSON经URL-safe Base64编码，去掉结尾等号；解码时补齐padding |
| 请求体 | 原始JPEG字节，不是multipart，也不是JSON中的Base64图片 |

以下为元数据结构示例，不是可直接上传的真实图片记录：

上表的 `\u007c` 表示单个竖线字符 U+007C，不是包含反斜杠的六个字符；三个字符串以竖线连接后按UTF-8编码计算摘要。

```json
{
  "video_id": "example-video-generation",
  "source_video": "video_20261102_100000.mp4",
  "camera_id": "CAM01",
  "kind": "latest",
  "requested_offset_seconds": 3598.0,
  "actual_offset_seconds": 3598.0,
  "captured_at": "2026-11-02T10:59:58.000+08:00",
  "water_time": "2026-11-02T10:35:58.000+08:00",
  "target_time": "2026-11-02T11:23:58.000+08:00",
  "time_source": "filename_start_plus_normalized_video_pts",
  "time_offset_seconds": 0.0,
  "processing_version": "field_v2",
  "watermark_added": false,
  "original_pixels_preserved": true
}
```

客户端还记录 extracted_at、耗时及本地文件信息。`original_pixels_preserved` 在本程序中表示不新增水印/叠图，不表示视频解码后JPEG编码完全无损。

新接收成功HTTP201，重复确认HTTP200，响应均含 `status`（stored/duplicate）、`upload_id`、`file`（相对save_dir路径）。相同ID不同图片摘要返回409；请求/摘要问题400；磁盘等存储错误507。健康接口为 `GET /api/v1/health`，含 received_frames、free_gb。

接收端保存 `images/日期/CAM01_时间_毫秒_ID片段.jpg` 及同名JSON，登记SQLite。JSON追加 received_at、sha256、upload_id、image_file。不应把SQLite数据库内部结构当作长期平台API契约。

## 与平台集成的落地方式

优先保留现有客户端和8765接收服务，在整体平台服务器上接收完成后，由适配模块登记图片及元数据。整体平台也可以实现相同上传协议接替接收服务；只有行为和返回协议兼容，客户端才能只改server_url。

当前server_url配置只支持HTTP主机和端口，不支持带路径前缀、HTTPS或认证参数。若整体平台统一网关要求其他形式，需要调整适配，不能只修改配置宣称兼容。现有程序无认证，仅用于受控内网，不开放到公网。

图片保存位置持久配置。平台登记的是图片ID、采集时间与可读位置，业务按时间匹配，再用ID读取文件。算法服务和平台不在同一电脑时，平台本地路径不是算法服务可读路径，需共享可读目录或由平台传送图片内容。

当前接收上限20 MB，而模型图片上传上限10 MB。这是现有协议差异，不能直接认为所有接收图片都可推理；集成时统一限制或采用保留原图的服务端读取方案，不擅自覆盖原图压缩。

## 时间严格对应的验收要求

现接收端校验摘要、部分元数据和JPEG首尾标记，尚不等于独立验证全部时间关系，也不等于完整解码验证。这些必须纳入平台适配测试：

1. 文件名解析的视频开始时间 + 实际帧偏移 + 明确的时间偏移，应与captured_at一致；请求偏移不替代实际偏移。
2. water_time=captured_at−24分钟；target_time=captured_at+24分钟。检查时区、跨日和毫秒舍入；不能用一分钟匹配容差掩盖元数据内部错误。
3. 实际水质匹配才允许≤60秒偏差，并把偏差保存到周期；缺失、冲突和不可读图像明确记录。
4. 同一视频的一次最新有效预测不因上传重试而重复。其余interval图片只保存，不逐张制造小时预测报警。
5. 计算结果生成时重新计算剩余提前量，不采用抽帧时缓存的lead_seconds判断是否过期。
6. 先完成文件和元数据落盘、校验、平台登记，再标记可供预测；半写文件不进入模型。

无网络带回数据仍可沿用 `export_receiver.bat` 生成ZIP和SHA256，并通过 `backend/scripts/import_floc_bundle.py` 导入旧系统。这个离线批量导入不是未来平台实时图片登记接口。
