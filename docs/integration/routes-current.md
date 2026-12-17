# 当前实现接口索引

此文件从 FastAPI OpenAPI 自动生成，仅描述当前实现，不代表集成改造已经完成。
请求和返回字段的完整定义见同目录 openapi-current.json；业务语义及限制见 current-api.md。
无明确响应模型的接口可能只声明 object，不能据此认为返回字段已形成稳定契约。

| 方法 | 完整路径 | 请求格式 | 查询参数 |
| --- | --- | --- | --- |
| GET | `/api/v1/datasets/export/{kind}` | — | — |
| GET | `/api/v1/datasets/files` | — | — |
| POST | `/api/v1/datasets/files` | multipart/form-data | — |
| DELETE | `/api/v1/datasets/files/{file_id}` | — | — |
| GET | `/api/v1/datasets/mock/sensor-records` | — | limit, start_time, end_time |
| GET | `/api/v1/datasets/schema` | — | — |
| GET | `/api/v1/datasets/training-table/{task}` | — | start, end |
| POST | `/api/v1/datasets/training-table/{task}` | — | name, start, end, replace |
| POST | `/api/v1/dosage/recommendation` | application/json | — |
| GET | `/api/v1/health` | — | — |
| GET | `/api/v1/image-pipeline/last-run` | — | — |
| POST | `/api/v1/image-pipeline/run` | — | — |
| GET | `/api/v1/image-pipeline/status` | — | — |
| POST | `/api/v1/images/floc-assessment` | multipart/form-data | — |
| GET | `/api/v1/models/status` | — | — |
| POST | `/api/v1/multimodal/predict` | multipart/form-data | — |
| GET | `/api/v1/pipeline/cleaning-rules` | — | — |
| POST | `/api/v1/pipeline/floc-images` | — | — |
| GET | `/api/v1/pipeline/last-run` | — | — |
| POST | `/api/v1/pipeline/run` | application/json | — |
| GET | `/api/v1/pipeline/status` | — | — |
| POST | `/api/v1/predictions/effluent-turbidity` | application/json | — |
| GET | `/api/v1/runtime/alarms` | — | active_only, status, q, page, page_size |
| POST | `/api/v1/runtime/alarms/{alarm_id}/resolve` | application/json | — |
| GET | `/api/v1/runtime/config` | — | — |
| PATCH | `/api/v1/runtime/config` | application/json | — |
| GET | `/api/v1/runtime/cycles` | — | page, page_size |
| POST | `/api/v1/runtime/demo-cycle` | application/json | — |
| POST | `/api/v1/runtime/effluent` | application/json | — |
| POST | `/api/v1/runtime/human-action` | application/json | — |
| GET | `/api/v1/runtime/human-actions` | — | page, page_size |
| POST | `/api/v1/runtime/images` | application/json | — |
| POST | `/api/v1/runtime/missing` | application/json | — |
| POST | `/api/v1/runtime/prediction` | application/json | — |
| GET | `/api/v1/runtime/predictions` | — | page, page_size |
| POST | `/api/v1/runtime/simulation/pause` | — | — |
| POST | `/api/v1/runtime/simulation/resume` | — | — |
| POST | `/api/v1/runtime/simulation/start` | application/json | — |
| GET | `/api/v1/runtime/simulation/status` | — | — |
| POST | `/api/v1/runtime/simulation/stop` | — | — |
| POST | `/api/v1/runtime/sources/check` | application/json | — |
| GET | `/api/v1/runtime/sources/status` | — | — |
| POST | `/api/v1/runtime/storage/backup` | — | — |
| GET | `/api/v1/runtime/storage/status` | — | — |
| POST | `/api/v1/runtime/water` | application/json | — |
| POST | `/api/v1/shadow/backup` | — | — |
| POST | `/api/v1/shadow/events` | application/json | — |
| GET | `/api/v1/shadow/export` | — | mode |
| GET | `/api/v1/shadow/jobs` | — | mode, page, page_size, state |
| GET | `/api/v1/shadow/jobs/{job_id}/attempts` | — | page, page_size |
| POST | `/api/v1/shadow/jobs/{job_id}/retry` | — | — |
| GET | `/api/v1/shadow/status` | — | — |
| GET | `/api/v1/training/algorithms` | — | — |
| GET | `/api/v1/training/datasets` | — | — |
| POST | `/api/v1/training/deactivate` | — | task |
| GET | `/api/v1/training/experiments` | — | — |
| POST | `/api/v1/training/experiments` | application/json | — |
| DELETE | `/api/v1/training/experiments/{experiment_id}` | — | — |
| GET | `/api/v1/training/experiments/{experiment_id}` | — | — |
| POST | `/api/v1/training/experiments/{experiment_id}/activate` | — | — |
| GET | `/api/v1/videos` | — | — |
| POST | `/api/v1/videos` | multipart/form-data | — |
| POST | `/api/v1/videos/batch-extract` | application/json | — |
| GET | `/api/v1/videos/batch-extract/status` | — | — |
| GET | `/api/v1/videos/browse` | — | path |
| POST | `/api/v1/videos/ingest/init` | application/json | — |
| POST | `/api/v1/videos/ingest/{video_id}/done` | — | — |
| POST | `/api/v1/videos/ingest/{video_id}/frame` | multipart/form-data | — |
| DELETE | `/api/v1/videos/{video_id}` | — | — |
| POST | `/api/v1/videos/{video_id}/extract-frames` | application/json | — |
| DELETE | `/api/v1/videos/{video_id}/file` | — | — |
| GET | `/api/v1/videos/{video_id}/frames` | — | — |
| GET | `/api/v1/videos/{video_id}/frames/{file_name}` | — | — |
| POST | `/api/v1/videos/{video_id}/screen-frames` | — | — |

共 74 个 HTTP 操作。不包含独立 8765 抽帧接收服务，其协议见 frame-integration.md。
