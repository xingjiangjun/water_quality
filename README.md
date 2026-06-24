# 水质混凝投药与矾花图像预测平台

水处理混凝投药辅助决策原型系统：基于 Vue 3 + FastAPI，含数据清洗流水线、多框架模型训练与激活机制、矾花图像特征提取。预测由各任务激活的训练模型提供，配套清晰的 API 契约。

> **重要说明**：本系统为算法辅助决策原型，预测结果仅供参考、不直接控制投药设备。出水浊度预测、加药推荐、矾花评估均需先训练并激活对应模型，未激活时接口返回明确提示而非用 mock 兜底。

## 工艺滞后关系（核心域逻辑）

```text
投药时刻      t
矾花图像      t + 24 min
出水浊度标签  t + 48 min
```

例如 1:00 投药与原水工况 → 1:24 矾花图像 → 1:48 对应出水浊度。代码中以常量固定：

```python
FLOC_LAG_MINUTES = 24
EFFLUENT_LAG_MINUTES = 48
FLOC_TO_EFFLUENT_LAG_MINUTES = 24
```

## 技术栈

- **前端**：Vue 3 + TypeScript + Vite + Vue Router + Pinia + Element Plus + ECharts + Axios + Day.js
- **后端**：Python 3.11+ + FastAPI + Pydantic v2 + Uvicorn
- **测试**：Pytest（后端 41 个用例）

## 快速启动

### 同时启动前后端

```bash
./start_all.sh
```

默认后端 `http://127.0.0.1:8000`，前端 `http://127.0.0.1:5173`。如需临时改端口：

```bash
BACKEND_PORT=8010 FRONTEND_PORT=5180 ./start_all.sh
```

### 后端（端口 8000）

```bash
cd backend
python3 -m venv .venv            # 已创建则跳过
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
```

接口文档：http://localhost:8000/docs

### 前端（端口 5173）

```bash
cd frontend
npm install
npm run dev
```

访问 http://localhost:5173 。开发模式下 Vite 将 `/api` 代理到 `http://localhost:8000`；如后端部署在其他地址，复制 `frontend/.env.example` 为 `.env` 并设置 `VITE_API_BASE_URL`。

### 运行后端测试

```bash
cd backend
.venv/bin/python -m pytest app/tests -q
```

## 数据流水线（真实数据接入）

**方式一（推荐）**：打开网页「数据中心 → 数据处理」标签页，拖拽上传 xlsx / csv、
配置参数后点击「运行数据清洗流水线」，页面展示运行日志与统计并可直接下载产物 CSV。
CSV 自动尝试 utf-8 / GB18030 编码（水厂中文导出多为 GB18030）。

**方式二（命令行）**：将 xlsx / csv 放入根目录 `data_samples/` 后执行：

```bash
cd backend
.venv/bin/python scripts/build_dataset.py   # 可选 --lag-minutes --concentration --year
```

文件名需包含类别关键字（`chemical` / `water_quality` / `flow` / `temperature` / `加药指标`），
**每类可放多个文件**（如按月导出的多张表），自动纵向合并、按分钟去重；
网页上传的文件存于 `backend/storage/raw_uploads/`，与 `data_samples/` 一同参与处理。
清洗规则：零值剔除、低流量（&lt;100 m³/h）剔除、浊度连续 30 分钟不变的卡值剔除。

**列名变化的处理**：水质表 / 流量表按**表头名称**取列（对列顺序变化、新增列鲁棒），
缺少必需列会直接报错而非静默取错列。若导出列被改名，只需在 `pipeline_service.py`
的 `WATER_QUALITY_COLUMNS` / `FLOW_COLUMNS` 别名表里补上新列名即可，无需改动其它逻辑。
出水浊度标签默认取「二期西出水浊度」，换工艺段也在该别名表里改。

**合并水质流量表（wq_flow）**：水质表与流量表合并为一张表时也支持，列名为 tag 代码
（`datatime` / `tagd_yszd` 原水浊度 / `tagd_ysph` 原水 pH / `taga_jsw` 二期西进水流量 /
`tagd_bzdw` 二期西沉清池出水浊度＝出水浊度标签；`tagd_yswd` 原水温度多为 0，忽略，温度仍取日级水温表）。
该表**按内容自动识别**（含 tag 列即判定），文件名无需含关键字；列名经 `WQ_FLOW_COLUMNS` 别名表映射。
此时无需再单独提供 water_quality / flow 两张表；投药表、水温表、加药指标照旧。

输出两个文件：

| 文件 | 用途 |
| --- | --- |
| `backend/storage/processed/train_tabular_forward.csv` | **训练数据**：t 时刻特征 + t + 48 min 二期西出水浊度标签 |
| `backend/storage/processed/merged_sensor.csv` | 分钟级合并表，后端自动读取并在看板/数据管理页展示 |
| `backend/storage/processed/last_run.json` | 最近一次任务链、参数、输入输出和统计 |
| `backend/storage/processed/data_quality_report.json` | 结构化数据质量报告 |
| `backend/storage/processed/data_quality_report.md` | 人工快速查看的数据质量报告 |

处理逻辑：三张分钟级表取交集时段合并 → 补日级水温与当期加药指标 →
投药折算（kg/kt = pac2 × 60 × 浓度 ÷ 流量 × 1000，浓度默认 0.294 kg/L）→ t + 48 min 滞后对齐。
跑完后重启（或直接刷新）后端即可在页面上看到新数据。

## 矾花视频批量抽帧（本地处理，免上传）

GB 级视频不必通过浏览器上传。把硬盘挂到本机后，直接指向视频目录批量抽帧，
帧落进后端存储，网页「数据中心 → 图像数据处理」立即可见：

```bash
cd backend
.venv/bin/python scripts/extract_frames.py --video-dir /挂载点/floc_videos \
    --interval 300 --camera-id CAM-01 --time-offset -59 --screen
```

- 视频文件名需形如 `video_20250908_222010`（自动解析起始时间）
- `--time-offset` 修正相机 OSD 时钟与文件名的时间差（秒）
- `--screen` 抽帧后顺带质量筛查；`--force` 重抽已处理视频
- 已抽过的视频默认跳过，可重复运行；处理后无需上传、无需逐个删除

### 服务器批量抽帧（硬盘插服务器）

部署后硬盘插到服务器，把挂载点加入后端环境变量 `VIDEO_SOURCE_DIRS`（逗号分隔），
即可在「数据中心 → 图像数据处理 → 服务器批量抽帧」选目录、一键后台批量抽帧入库，
无需上传视频。已抽过的视频自动跳过，可随时停、续传。

```bash
# 部署时（示例）
export VIDEO_SOURCE_DIRS=storage/floc_videos,/mnt/floc_drive
```

### 视频在另一台机器（如 Windows）

视频挂在自己电脑的硬盘、后端在另一台服务器时，用 `scripts/extract_and_upload.py`
在视频所在机器上本地抽帧并把帧（很小）自动上传到服务器，免传 GB 级视频：

```bash
# 在视频所在机器（Windows）执行，需 Python + ffmpeg + pip install requests
python scripts/extract_and_upload.py --video-dir "D:\floc_videos" \
    --server http://<服务器局域网IP>:5173 --interval 300 --time-offset -59 --screen
```

`--server` 指向前端（5173，已开放局域网，自动转发到后端）；时间水印由服务器端烧录。

### 矾花特征提取与图像训练集

抽帧 + 质量筛查后，在「图像数据处理」页点「提取特征并生成训练集」：对合格帧用传统 CV
（暗场分割 + 连通域统计）提取矾花数量/面积/直径/纹理/边缘等 14 个特征，按帧时刻 τ 对齐
τ + 24 min 出水浊度（取自 `merged_sensor.csv`），生成 `train_image_forward.csv`。
特征缓存进 frames.json，重跑只对新帧提取。出水浊度标签直接取自**水质表**（二期西出水浊度），
**不依赖投药量/流量/加药指标表**——缺这些表也能做矾花预测；无水质表时回退 merged_sensor.csv。

矾花图像评估页（`/assessment/floc-image`）上传图像后提取真实特征：需先在「模型训练」用
train_image_forward 训练并激活图像模型（激活到矾花评估任务，与出水浊度模型互不影响），
未激活时接口返回 400 并提示先激活模型，不再给 mock 预测。

## 主要页面

| 路由 | 页面 | 说明 |
| --- | --- | --- |
| `/` | 首页看板 | 功能入口、运行趋势、数据质量概览 |
| `/prediction/turbidity` | 出水浊度预测 | t 时刻水质 + 投药量 → t + 48 min 出水浊度 |
| `/recommendation/dosage` | 加药量推荐 | 目标出水浊度 → 推荐剂量 + 候选剂量曲线 |
| `/assessment/floc-image` | 矾花图像评估 | 上传图像 → 状态评估 + 出水浊度预测（图像时刻 + 24 min） |
| `/prediction/multimodal` | 多模态预测 | t 水质投药 + t+24min 矾花图像 → t+48min 出水浊度（需激活多模态模型，实验性） |
| `/data/management` | 数据管理 | 四类核心数据展示（无真实数据时回退演示数据） |
| `/data/schema` | 字段与数据集 | 8 张规划数据表的字段定义 |
| `/model` | 模型中心 | 模型训练（多框架对比 + 激活）/ 模型状态 |
| `/settings` | 系统设置 | 滞后常量等只读配置 |

## 模型训练（模型中心 → 模型训练）

用流水线产出的 `train_tabular_forward` 训练出水浊度正向模型，支持横向对比：

- **数据集**：表格（水质+投药）/ 图像（矾花特征）/ 多模态（两者融合），训练页可切换
- **框架**：持值/线性基线 + LightGBM / CatBoost / XGBoost / 随机森林 + MLP / TabNet / FT-Transformer（深度框架自动用 GPU）
- **配置**：选特征、调超参、设训练/测试比例（按时间顺序切分，不打乱）
- **评估**：MAE / RMSE / R² / 达标率 + 预测散点 + 特征重要度
- **激活**：把某个实验设为当前模型，**出水浊度预测与加药推荐立即改用它**；
  用了预测时拿不到的特征（如澄清池浊度）的实验可离线对比但不能激活

> 数据不全时框架高低仅供参考；全量数据到位后固定特征与切分重跑即可公平对比。

## 主要 API（前缀 `/api/v1`）

| 方法 | 路径 | 功能 |
| --- | --- | --- |
| GET | `/health` | 健康检查 |
| POST | `/predictions/effluent-turbidity` | 出水浊度预测 |
| POST | `/dosage/recommendation` | 加药量推荐 |
| POST | `/images/floc-assessment` | 矾花图像评估（multipart） |
| GET | `/datasets/schema` | 数据表定义 |
| GET | `/datasets/mock/sensor-records` | mock 传感器数据 |
| GET | `/models/status` | 模型状态 |

详细请求/响应示例见 `docs/api-contract.md` 与 FastAPI 自动文档。

## 模型与规则辅助说明

- **预测模型**：出水浊度、加药推荐、矾花评估、多模态均由「模型训练」中激活的**真实训练模型**提供
  （LightGBM / CatBoost / XGBoost / 随机森林 / MLP / TabNet / FT-Transformer 等），未激活则接口返回 400 提示。
- **加药推荐算法**：以激活的出水浊度模型为正向模型，从低到高扫描候选剂量，返回满足「目标 − 安全裕度」的最低剂量；不可达时返回最大剂量并标记高风险。
- **规则辅助**（`services/mock_models`，仅做包装而非预测）：风险等级判定、输入越界告警等基于阈值的规则函数。
- **演示数据**：未运行数据流水线时，看板与数据管理回退到确定性演示数据，并在界面标注来源。

## 项目结构

```text
backend/   FastAPI 应用（api / schemas / services / mock_models / tests）
frontend/  Vue 3 应用（views / components / api / stores / types）
docs/      API 契约文档
```

## 下一步规划

1. 真实数据导入与校验流水线（已完成清洗/对齐/导出）
2. 多框架表格模型训练与激活（已完成）
3. 图像特征提取流水线（已完成）与 CNN 矾花模型
4. 模型注册与版本管理
5. 加药推荐影子运行评估
