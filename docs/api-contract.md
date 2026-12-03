# API 契约（v1）

> 本页为早期 demo 说明，包含已过期的字段及路由（例如 `PUT /models/active` 当前不存在）。平台集成请以 [集成交接说明](integration/README.md)、[当前接口](integration/current-api.md)及自动生成的 [OpenAPI](integration/openapi-current.json) 为准。下文历史示例不作为本次交付契约。

统一前缀：`/api/v1`。完整可交互文档见 FastAPI 自动生成的 `/docs`。

## 滞后对齐约定

- 出水浊度预测、加药量推荐：`target_time = sample_time + 48 min`
- 矾花图像评估：`target_time = image_time + 24 min`（图像本身已滞后投药 24 min）

## GET /health

```json
{ "status": "ok", "service": "water-quality-platform-api", "version": "0.1.0" }
```

## 投药量单位口径

- 加药泵流量 `pac_pump_rate`：dm³/min（现场 pac2 口径）
- 加药指标：kg/kt（每千吨水 PAC 质量，数值上等于 mg/L）
- 换算：`kg/kt = 泵流量(L/min) × 60 × 浓度(kg/L) × 1000 ÷ 流量(m³/h)`，浓度默认 0.294 kg/L

## POST /predictions/effluent-turbidity

请求（投药输入直接为折算加药指标 kg/kt，与模型训练特征、加药推荐输出同口径）：

```json
{
  "sample_time": "2026-01-01T01:00:00",
  "raw_turbidity": 6.5,
  "raw_temperature": 27.0,
  "raw_ph": 7.9,
  "flow_rate": 1626.0,
  "coagulant_dosage_kg_per_kt": 42.0
}
```

校验：`raw_turbidity >= 0`，`0 <= raw_ph <= 14`，`0 <= raw_temperature <= 40`，`flow_rate > 0`，`coagulant_dosage_kg_per_kt >= 0`。

响应：

```json
{
  "sample_time": "2026-01-01T01:00:00",
  "target_time": "2026-01-01T01:48:00",
  "predicted_effluent_turbidity": 0.462,
  "uncertainty_range": [0.38, 0.58],
  "risk_level": "low",
  "model_name": "<激活的出水浊度模型名>",
  "explanation_items": [
    { "feature": "coagulant_dosage", "effect": "投药量增加，预测出水浊度下降" }
  ],
  "warnings": []
}
```

> 激活了训练模型时，`model_name` 为实验名称，`uncertainty_range` 基于该模型测试集 RMSE。

## POST /dosage/recommendation

搜索范围与输出均为加药指标口径（kg/kt），即水厂「加药指标」的动态化版本。请求：

```json
{
  "sample_time": "2026-01-01T01:00:00",
  "raw_turbidity": 6.5,
  "raw_temperature": 27.0,
  "raw_ph": 7.9,
  "flow_rate": 1626.0,
  "target_effluent_turbidity": 0.5,
  "min_dosage": 5.0,
  "max_dosage": 60.0,
  "dosage_step": 1.0,
  "safety_margin": 0.05,
  "coagulant_concentration": 0.294
}
```

校验：`min_dosage >= 0`，`max_dosage > min_dosage`，`dosage_step > 0`，`target_effluent_turbidity > 0`，`safety_margin >= 0`。

响应（节选）：

```json
{
  "sample_time": "2026-01-01T01:00:00",
  "target_time": "2026-01-01T01:48:00",
  "recommended_dosage": 43.0,
  "equivalent_pump_rate_lpm": 3.96,
  "predicted_effluent_turbidity": 0.449,
  "target_effluent_turbidity": 0.5,
  "safety_margin": 0.05,
  "risk_level": "low",
  "candidate_curve": [
    { "dosage": 42.0, "predicted_effluent_turbidity": 0.47 },
    { "dosage": 43.0, "predicted_effluent_turbidity": 0.449 }
  ],
  "model_name": "<激活的出水浊度模型名（作正向模型）>",
  "message": "推荐结果仅用于辅助决策，需结合现场工况和运行人员经验，不直接控制投药设备。"
}
```

目标不可达时返回 `recommended_dosage = max_dosage`、`risk_level = "high"`，并在 `message` 中说明。

## POST /images/floc-assessment（multipart/form-data）

字段：`file`（jpg/jpeg/png/webp，≤10MB）、`image_time`、`camera_id`、`camera_position`，可选 `raw_turbidity`、`raw_temperature`、`raw_ph`、`flow_rate`、`coagulant_dosage`。

响应：

```json
{
  "image_id": "floc-xxxxxxxxxxxx",
  "image_time": "2026-01-01T01:24:00",
  "target_time": "2026-01-01T01:48:00",
  "image_quality_score": 0.92,
  "floc_state": "适中",
  "predicted_effluent_turbidity": 0.43,
  "risk_level": "low",
  "features": { "floc_count": 128, "mean_area": 34.6, "texture_entropy": 0.72, "blur_score": 0.11 },
  "model_name": "<激活的图像模型名>",
  "message": "评估结果由激活的图像模型生成，特征经真实 CV 提取，仅供辅助决策。未激活模型时返回 400。"
}
```

`floc_state` 取值：偏小 / 适中 / 偏散 / 偏大 / 疑似过量 / 图像质量不足。

## GET /datasets/schema

返回数据表定义，分两类（`status` 字段区分）：

- `real`（已有真实数据）：`chemical_raw`、`water_quality_raw`、`flow_raw`、`temperature_daily`、`dosing_index`、`merged_sensor`、`train_tabular_forward`
- `planned`（规划中）：`operation_event_log`、`water_quality_lab_check`、`floc_image_raw`、`train_multimodal`

## GET /datasets/mock/sensor-records

查询参数：`limit`（1~500，默认 96）、`start_time`、`end_time`。

优先返回数据流水线输出的真实合并数据（`storage/processed/merged_sensor.csv`，由 `scripts/build_dataset.py` 生成），响应中 `data_source = "real"`；流水线未运行时回退到确定性 mock（`data_source = "mock"`）。`predicted_effluent_turbidity` 列由当前激活的浊度模型回填，供预测/实际对比。

## GET /models/status

返回模型注册表，每个条目含 task / task_title / is_active / selectable 等字段，按任务分组管理。

## PUT /models/active

切换某任务当前使用的模型：

```json
{ "task": "turbidity_prediction", "model_name": "<激活的出水浊度模型名>" }
```

返回更新后的完整注册表。激活选择持久化在 `backend/storage/model_selection.json`。
