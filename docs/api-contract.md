# API 契约（v1）

统一前缀：`/api/v1`。完整可交互文档见 FastAPI 自动生成的 `/docs`。

## 滞后对齐约定

- 出水浊度预测、加药量推荐：`target_time = sample_time + 48 min`
- 矾花图像评估：`target_time = image_time + 24 min`（图像本身已滞后投药 24 min）

## GET /health

```json
{ "status": "ok", "service": "water-quality-platform-api", "version": "0.1.0" }
```

## POST /predictions/effluent-turbidity

请求：

```json
{
  "sample_time": "2026-01-01T01:00:00",
  "raw_turbidity": 18.5,
  "raw_temperature": 16.2,
  "raw_ph": 7.4,
  "flow_rate": 1200.0,
  "coagulant_dosage": 22.0,
  "conductivity": 310.0,
  "alkalinity": 85.0,
  "coagulant_type": "PAC",
  "coagulant_concentration": 10.0
}
```

校验：`raw_turbidity >= 0`，`0 <= raw_ph <= 14`，`0 <= raw_temperature <= 40`，`flow_rate >= 0`，`coagulant_dosage >= 0`。

响应：

```json
{
  "sample_time": "2026-01-01T01:00:00",
  "target_time": "2026-01-01T01:48:00",
  "predicted_effluent_turbidity": 0.467,
  "uncertainty_range": [0.383, 0.583],
  "risk_level": "low",
  "model_name": "tabular_turbidity_mock_v1",
  "explanation_items": [
    { "feature": "raw_turbidity", "effect": "原水浊度处于常规范围，对出水影响有限" },
    { "feature": "coagulant_dosage", "effect": "投药量增加，预测出水浊度下降" }
  ],
  "warnings": []
}
```

## POST /dosage/recommendation

请求：

```json
{
  "sample_time": "2026-01-01T01:00:00",
  "raw_turbidity": 18.5,
  "raw_temperature": 16.2,
  "raw_ph": 7.4,
  "flow_rate": 1200.0,
  "target_effluent_turbidity": 0.5,
  "min_dosage": 5.0,
  "max_dosage": 60.0,
  "dosage_step": 1.0,
  "safety_margin": 0.05
}
```

校验：`min_dosage >= 0`，`max_dosage > min_dosage`，`dosage_step > 0`，`target_effluent_turbidity > 0`，`safety_margin >= 0`。

响应（节选）：

```json
{
  "sample_time": "2026-01-01T01:00:00",
  "target_time": "2026-01-01T01:48:00",
  "recommended_dosage": 23.0,
  "predicted_effluent_turbidity": 0.432,
  "target_effluent_turbidity": 0.5,
  "safety_margin": 0.05,
  "risk_level": "low",
  "candidate_curve": [
    { "dosage": 22.0, "predicted_effluent_turbidity": 0.51 },
    { "dosage": 23.0, "predicted_effluent_turbidity": 0.432 }
  ],
  "model_name": "dosage_optimizer_mock_v1",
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
  "model_name": "floc_image_mock_v1",
  "message": "评估结果由 mock 模型生成，仅用于界面联调演示，不代表真实图像分析。"
}
```

`floc_state` 取值：偏小 / 适中 / 偏散 / 偏大 / 疑似过量 / 图像质量不足。

## GET /datasets/schema

返回 8 张规划数据表定义：`sensor_raw`、`floc_image_raw`、`operation_event_log`、`water_quality_lab_check`、`floc_image_features`、`train_tabular_forward`、`train_image_forward`、`train_multimodal`。

## GET /datasets/mock/sensor-records

查询参数：`limit`（1~500，默认 96）、`start_time`、`end_time`。返回确定性生成的 mock 传感器时序数据。

## GET /models/status

返回 mock 模型注册表（model_name / model_type / status / version / last_updated / input_schema / output_schema / notes）。
