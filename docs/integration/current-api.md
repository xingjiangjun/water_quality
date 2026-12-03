# 当前实现接口说明

以下是当前代码接口，路径以 `/api/v1` 开头。目标集成差异见 [待改造项](target-workflow.md)。全部字段类型、默认值和约束以同目录 `openapi-current.json` 为机器可读依据；动态 dict 返回尚未全部建模。

## 通用约定

- 对接统一使用带时区 ISO 8601，例如 `2026-11-02T10:35:58+08:00`。当前部分旧接口仍接受无时区时间，不应沿用该歧义。
- 浊度 NTU，温度 ℃，pH 无量纲，瞬时流量 m³/h，加药指标 kg/kt，泵流量 dm³/min（数值等于 L/min），药液浓度 kg/L。
- 工程现用换算：`剂量 = 泵流量 × 60 × 浓度 × 1000 / 处理流量`。浓度沿用系统配置，保留变更生效时间；实际流量为零或缺失时不计算。人工预设指标不是实际剂量的测量证据。
- `sample_time` 为输入水质实际采集时刻，非请求发起时间；`target_time` 为预测对象的出水测量时刻。
- HTTP 422 通常表示请求校验失败；400 常见于模型不可用、业务输入或图片错误；异常可能返回 500。部分图像业务失败返回 HTTP 200，因此必须同时检查 `prediction_status` 和预测值是否为空。
- `uncertainty_range` 当前是预测值加减测试 RMSE（下界截到零），不是经校准的概率置信区间。`explanation_items` 基于特征重要度等描述，不是投药因果解释。
- 健康正常不代表所有模型可用。先调用 `/health` 和 `/models/status`；不要把模型缺失替换成伪造预测。

## 出水浊度预测

`POST /predictions/effluent-turbidity`，JSON：

```json
{
  "sample_time": "2026-11-02T10:00:00+08:00",
  "raw_turbidity": 6.5,
  "raw_temperature": 27.0,
  "raw_ph": 7.9,
  "flow_rate": 1626.0,
  "coagulant_dosage_kg_per_kt": 42.0
}
```

六个字段均必填，其中五项数值是模型特征。原水浊度和剂量 ≥0，温度 0～40，pH 0～14，流量 >0。

返回 `sample_time`、`target_time`（+48 分钟）、`predicted_effluent_turbidity`、`uncertainty_range`、`risk_level`、`model_name`、`explanation_items`、`warnings`。

当前 Schema 仍有可选 `current_effluent_turbidity`，运行逻辑可能据此使用辅助模型，返回 warnings 也可能包含输入模式说明。**平台调用不要传这个字段；移除字段和对应说明是已确认的待改造项，并未在本次文档交付中执行。** 若人为激活依赖历史的旧模型，仍可能回查本地历史表并失败；集成发布要检查模型输入兼容性，不能只检查路由是否可调用。

当前调用会尝试写入本地 runtime 预测周期并触发本地报警逻辑，记录失败被忽略。因此它还不是完全无副作用的纯计算接口，也不能以 HTTP 200 证明留存成功。集成时应将正式留存交给平台并明确本地副作用开关/移除策略。

## 加药量推荐

`POST /dosage/recommendation`，JSON：

```json
{
  "sample_time": "2026-11-02T11:02:00+08:00",
  "raw_turbidity": 6.5,
  "raw_temperature": 27.0,
  "raw_ph": 7.9,
  "flow_rate": 1626.0,
  "target_effluent_turbidity": 0.3,
  "min_dosage": 5.0,
  "max_dosage": 60.0,
  "dosage_step": 1.0,
  "safety_margin": 0.05
}
```

| 字段 | 必填 | 语义 |
| --- | --- | --- |
| sample_time 和四项原水/流量 | 是 | 当前用于指导后续投药的工况；不是旧图片对应的水质 |
| target_effluent_turbidity | 是 | 目标出水上限，NTU，>0 |
| min_dosage / max_dosage | 否 | 默认 5 / 60 kg/kt，最大值必须大于最小值 |
| dosage_step | 否 | 默认 1 kg/kt，候选剂量间距，不是调药周期或强制操作幅度 |
| safety_margin | 否 | 默认 0.05 NTU；搜索判据为预测值 ≤ 目标上限减裕度 |
| coagulant_concentration | 否 | kg/L，留空使用 runtime 配置；用于剂量换算泵流量 |

当前 Schema 对流量接受零，平台对接应先拒绝零流量推荐；目标小于等于裕度也应在适配层拒绝或明确处理，当前 Schema 没有该交叉约束。

返回字段：`sample_time`、`target_time`（+48 分钟）、`recommended_dosage`（kg/kt）、`equivalent_pump_rate_lpm`（dm³/min）、`predicted_effluent_turbidity`、`target_effluent_turbidity`、`safety_margin`、`risk_level`、`dose_sensitive`、`candidate_curve`（剂量/预测值列表）、`model_name`、`explanation_items`、`message`。

使用独立 `dosage_forward` 模型，不是直接调用出水预测任务的模型。现算法搜索候选剂量，并在可行时收窄到训练剂量范围；`dose_sensitive=false` 表示模型对候选剂量不敏感，不能把输出解释为可靠的最佳剂量。没有满足目标的候选时，当前仍返回最大搜索剂量并附警告；平台不能只取这个数。拟改为明确的不可行状态，禁止当作有效推荐。

当前会尝试写本地 runtime 推荐记录。推荐不是人工实际执行，不会控制设备，也不是节药证明。

## 多模态预测及共用图像能力

`POST /multimodal/predict`，`multipart/form-data`，必填：

| 字段 | 内容 |
| --- | --- |
| file | 图片文件二进制；jpg/jpeg/png/webp，最多 10 MB |
| sample_time | 图片实际采集时刻减 24 分钟所对应的水质基准时间 |
| raw_turbidity / raw_temperature / raw_ph / flow_rate | 对应水质记录 |
| coagulant_dosage_kg_per_kt | 同一基准时间的实际加药指标 |

当前没有 `image_time`、`image_id` 或图片路径入参。**响应 image_time 是 sample_time+24 分钟推算值，不证明文件确实拍摄于那个时刻。** 平台必须先做真实时间匹配；正式适配需显式传递图片实际时间并校验。数值表单当前也没有与 JSON 预测接口同等完整的范围约束，需统一。

返回：`sample_time`、`image_time`、`target_time`、`predicted_effluent_turbidity`、`prediction_status`、`uncertainty_range`、`risk_level`、`image_quality_score`、`floc_state`、`features`、`model_name`、`message`。`features` 含 `floc_count`、`mean_area`、`texture_entropy`、`blur_score`。图像质量不合格时可能 HTTP 200 且 `prediction_status=invalid_image`、预测值与区间为空。

上传会在后端 `UPLOAD_DIR`（默认 `storage/uploads`）保存新文件；当前不是从平台图片库按编号读取。请求重试可能产生额外上传副本，需在集成适配中处理。

旧 `POST /images/floc-assessment` 同样为 multipart，必填 `file`、`image_time`，`camera_id` 默认 `CAM-01`，`camera_position` 默认“絮凝池末端”。不接收旧文档曾列出的原水字段。返回还包括 `image_id`；目标时刻为图片+24分钟。该接口保留兼容，正式主流程使用多模态返回的共用质量与特征信息，不要求重复调用。

## 数据清洗和模型训练

| 当前接口 | 行为及集成限制 |
| --- | --- |
| GET /datasets/schema、GET/POST /datasets/files | 本地表定义、文件登记/上传，不是平台数据库连接器 |
| GET /datasets/export/{kind} | 下载已有处理产物；可选 kind 查当前实现，不传任意路径 |
| POST /pipeline/run | 启动本地表格清洗后台任务；请求 lag_minutes 默认48、concentration 默认0.294、year 默认2025、可选 range_rules |
| GET /pipeline/status、/pipeline/last-run、/pipeline/cleaning-rules | 当前清洗状态、上次报告、默认规则；尚非多任务 job_id 契约 |
| POST /pipeline/floc-images | 返回501的占位接口，不要调用它做图像流水线 |
| POST /image-pipeline/run；GET /image-pipeline/status、/image-pipeline/last-run | 当前图像训练数据处理入口，依赖本地登记的图片及表格数据 |
| GET /training/algorithms、/training/datasets | 查询算法参数和本地训练数据集目录 |
| POST /training/experiments | **同步训练**，请求含 algorithm、features；dataset_name 默认 train_tabular_forward，另可传 name、params、train_ratio（默认0.8）、start_time、end_time |
| GET /training/experiments、/training/experiments/{experiment_id} | 实验列表、详情及评估 |
| POST /training/experiments/{experiment_id}/activate | 改变该任务当前模型，属于有副作用的发布操作 |
| POST /training/deactivate?task=... | 清除激活状态；旧注释提到 mock 不代表当前预测有 mock 兜底 |
| DELETE /training/experiments/{experiment_id} | 删除模型产物，若为当前模型还会清除激活；不用于常规自动集成 |

训练和清洗能力纳入平台正式集成，不要求现场人员操作底层参数。现版本依赖本地文件/预设，改为平台数据快照和后台任务仍需开发。同步训练请求超时不能直接重试，以免重复训练；未完成异步改造前，只在专门测试环境手动调用。

## 闭环追踪与日志

现有 `/runtime` 为 demo 自有留存，`/shadow` 为持久事件和推理任务体系。平台正式集成不应同时运行两套独立调度器处理同一业务。

- `/runtime/cycles`、`/runtime/predictions`、`/runtime/human-actions`：GET 分页，page 默认1、page_size 默认20且≤100。
- `/runtime/alarms`：GET 分页，加 status=all/active/resolved、q 搜索、active_only 兼容参数。
- `/runtime/human-action`：POST，姓名、原预测 sample_time、实际剂量等；`actual_applied_at` 是实际执行时间，不能用关闭报警时间替代。
- `/runtime/alarms/{alarm_id}/resolve`：POST；operator_name，adjusted 默认true，实际调药时必须填 actual_dosage_kg_per_kt，另可传 actual_applied_at、note。
- `/runtime/config`：GET/PATCH，浓度、报警阈值、连续次数、缺失阈值等；这是本地配置，不自动同步到整体平台。
- `/runtime/water`、`/images`、`/effluent`、`/prediction`、`/missing`：旧接入/记录入口，未来由平台适配统一承接，不要求再直连现场。
- `/shadow/events`：POST202 接收事件；kind 为 water/image/effluent，event_time、source 必填，mode 为 real/replay/simulation。图片事件须有允许目录下的 image_path，是元数据事件而不是图片上传。
- `/shadow/status`、`/shadow/jobs`、`/shadow/jobs/{job_id}/attempts`：状态与任务/尝试记录；任务列表支持分页、mode、state。
- `/shadow/jobs/{job_id}/retry`：POST 重试；`/shadow/export`：GET JSONL 导出；`/shadow/backup`：POST 本地备份。

其他视频管理、存储检查、模拟回放接口完整列于 [全部路由](routes-current.md)。模拟与真实数据必须隔离，不把 `/runtime/demo-cycle`、`/runtime/simulation/*`、`/datasets/mock/sensor-records` 当作正式现场数据来源。
