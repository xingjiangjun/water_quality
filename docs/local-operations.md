# 本地运行与数据产物

## 启动

在项目根目录运行：

```bash
./start_all.sh
```

默认端口：

- 后端：http://127.0.0.1:8000
- 前端：http://127.0.0.1:5173

如需临时改端口：

```bash
BACKEND_PORT=8010 FRONTEND_PORT=5180 ./start_all.sh
```

## Storage 目录

`backend/storage/` 是本地运行数据目录，不提交到 Git。

- `raw_uploads/`：网页上传的原始 Excel 数据。
- `processed/`：流水线输出的 CSV、运行记录和数据质量报告。
- `floc_videos/`：服务器端可登记/上传的视频原片。
- `floc_frames/`：抽帧图片与 `frames.json` 元数据。
- `models/`：训练实验、模型文件和激活模型记录。
- `uploads/`：单张图片评估等临时上传文件。

## 关键报告

表格数据流水线每次运行后会更新：

- `backend/storage/processed/last_run.json`：任务链、参数、输入文件、输出文件和统计。
- `backend/storage/processed/data_quality_report.json`：结构化质量报告，适合程序读取。
- `backend/storage/processed/data_quality_report.md`：人工快速查看的质量报告。

这些文件可删除后重跑生成；但删除 `floc_frames/`、`models/`、`raw_uploads/` 会影响当前数据和模型。
