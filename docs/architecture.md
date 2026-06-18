# 系统架构

水质混凝投药与矾花图像预测平台的整体结构。配合 `README.md`（如何运行）与
`docs/api-contract.md`（接口细节）阅读。

## 全局数据流

```
                          ┌─────────────────── 三条数据线 ───────────────────┐

表格线：  水厂导出 xlsx ──► 数据清洗流水线 ──► merged_sensor.csv ──┐
         (chemical/water_quality/flow/temperature/加药指标)        │
                                                                  ├─► train_tabular_forward.csv
矾花线：  视频 ──► 抽帧 ──► 质量筛查 ──► 特征提取 ──► 出水浊度对齐 ─┤   train_image_forward.csv
                                              (标签取自水质表)     │
多模态：  图像样本 + t-24 水质投药 拼表 ─────────────────────────┘   train_multimodal.csv

                          └──────────────────────────────────────────────────┘
                                              │
                        模型训练（9 算法 × 3 数据集，可对比、可激活）
                                              │
        ┌─────────────────────┼─────────────────────┬─────────────────────┐
   turbidity_prediction    floc_assessment       multimodal
        │                       │                     │
   出水浊度预测页            矾花图像评估页          多模态预测页
   加药量推荐页（共用正向模型 + 剂量搜索）
```

## 工艺滞后（贯穿全程）

```
投药时刻 t  →  矾花图像 t+24min  →  出水浊度 t+48min
```
- 表格模型：t 特征 → t+48 出水浊度（`EFFLUENT_LAG_MINUTES=48`）
- 图像模型：τ 帧特征 → τ+24 出水浊度（`FLOC_TO_EFFLUENT_LAG_MINUTES=24`）
- 多模态：t 水质 + (t+24) 图像 → t+48 出水浊度

## 后端结构（backend/app）

```
api/v1/        路由：health, predictions, dosage, images, multimodal,
               datasets, pipeline, videos, image_pipeline, training, model_status
schemas/       Pydantic 请求/响应模型
services/      业务逻辑
  pipeline_service.py     表格清洗流水线（后台任务 + 进度）
  video_service.py        视频管理、抽帧、质量筛查、远程帧接收
  floc_features.py        矾花特征提取（暗场分割 + 连通域统计）
  frame_quality.py        帧质量筛查（锐度/亮度/过曝）
  image_pipeline.py       图像特征 + 滞后对齐 + 多模态拼表（后台任务）
  image_service.py        矾花图像评估（真实特征 + 激活模型，未激活返回 400）
  multimodal_service.py   多模态预测（水质 + 图像）
  prediction_service.py   出水浊度预测（激活模型，未激活返回 400）
  dosage_service.py       加药推荐（以激活浊度模型为正向模型 + 剂量搜索）
  dataset_service.py      数据表定义 + 传感器记录
  model_status_service.py 模型注册表 + 任务激活
  mock_models/            规则辅助函数（风险等级/输入告警，非预测兜底）
ml/            训练框架
  datasets.py             3 个数据集配置（时间列、特征目录、目标任务）
  algorithms/             9 个算法插件（基线/GBDT/神经/深度），统一接口
  trainer.py              加载 → 时间切分 → 训练 → 评估 → 存实验
  registry.py             实验注册表 + 模型产物（joblib）
  active_model.py         按任务激活模型，预测时优先用激活模型
core/          config / constants / units（投药量换算）
```

## 关键设计

1. **激活机制**：每个任务（turbidity_prediction / floc_assessment / multimodal）
   各自激活一个训练模型；预测服务用激活模型，未激活时返回 400 提示而非 mock 兜底。三任务互不影响。

2. **可替换实现**：训练框架按统一接口产出模型；激活即生效，可随时切换/回滚。
   特征提取、质量筛查同理（传统 CV 现可换 CNN，接口不变）。

3. **后台任务**：清洗、特征提取等长任务在后端独立线程运行，前端轮询进度，
   切换页面/刷新不中断。

4. **单位口径统一**：投药量全流程用 kg/kt（= mg/L）；预测输入、模型特征、
   推荐输出口径一致。

5. **数据解耦**：图像线出水浊度标签直接取自水质表，不依赖投药量表。

## 存储（均为文件，未用数据库）

```
storage/
  processed/        清洗/对齐产物 CSV + 运行报告
  floc_videos/      视频原片
  floc_frames/      抽帧图片 + 帧元数据(frames.json，含特征/质量/标签)
  models/           实验注册表 + .joblib 模型 + 激活状态
  raw_uploads/      网页上传的原始 xlsx
  uploads/          评估上传的图片
```

## 当前状态与待办

- **已完成**：三条数据线、9 算法训练对比、各任务激活、四个使用页面、
  视频抽帧（网页/脚本/远程上传三种方式）、GPU 深度框架。
- **暂隐藏**：运行事件、化验数据（无真实数据，待接入）。
- **未做（按需）**：部署打包（Docker）、数据库持久化、用户/权限、
  加药推荐影子运行、历史预测-实际对比、告警。
- **受数据限制**：各模型精度有待数据积累后重训提升（尤其多模态需投药量表扩展时段）。
