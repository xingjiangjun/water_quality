# CLAUDE.md

## Project name

Water Quality Coagulation Prediction Platform

## Project language

Use Chinese for user-facing labels, comments that explain domain logic, mock data labels, README descriptions, and UI text.

Use English for code identifiers, file names, API paths, database table names, Pydantic models, TypeScript interfaces, and environment variables.

---

## 1. Project overview

This project is a web application foundation for a water-treatment coagulation dosing and floc-image prediction system.

The final system should support three main workflows:

1. Effluent turbidity prediction  
   Given water-quality parameters and coagulant dosage at time `t`, predict the lag-aligned effluent turbidity at `t + 48 min`.

2. Dosage recommendation  
   Given current water-quality parameters and a target effluent turbidity, recommend a safe and relatively low coagulant dosage.

3. Floc image assessment  
   Given a floc image captured at time `t + 24 min`, estimate the corresponding effluent turbidity at `t + 48 min` and provide a simple coagulation-state assessment.

At this stage, the goal is to build a clean Vue + FastAPI website framework with mock model adapters and clear API contracts. Do not implement real machine-learning training unless explicitly requested.

---

## 2. Important domain assumptions

The project uses a known process lag relationship:

```text
Base dosing time: t
Floc image time: t + 24 min
Effluent turbidity label time: t + 48 min
```

Example:

```text
1:00 dosing and raw-water condition
1:24 floc image
1:48 corresponding effluent turbidity
```

In code, preserve these constants:

```text
FLOC_LAG_MINUTES = 24
EFFLUENT_LAG_MINUTES = 48
FLOC_TO_EFFLUENT_LAG_MINUTES = 24
```

Do not re-explain, reinterpret, or change this lag logic unless the user explicitly asks.

---

## 3. Current development goal

Build a website skeleton that demonstrates the full product structure:

- Vue frontend
- FastAPI backend
- Mock model services
- Clear API contracts
- Data-management pages
- Prediction pages
- Image-upload page
- Basic dashboard
- Clean project structure
- Easy future replacement of mock models with real models

The website does not need to connect to real water-plant data yet. Use mock data and mock prediction outputs.

---

## 4. Non-goals for this stage

Do not do the following unless explicitly requested:

1. Do not implement real model training.
2. Do not download external datasets.
3. Do not claim the model is production-ready.
4. Do not implement real closed-loop dosing control.
5. Do not connect to PLC, SCADA, dosing pumps, or water-plant hardware.
6. Do not build a complex permission system unless requested.
7. Do not over-engineer microservices.
8. Do not store image binary data directly in the database.
9. Do not hardcode fake claims such as “saves 20% chemical usage”.
10. Do not add paid cloud dependencies.

The system should present all model outputs as decision-support results, not automatic control instructions.

---

## 5. Recommended technology stack

### Frontend

Use:

- Vue 3
- TypeScript
- Vite
- Vue Router
- Pinia
- Element Plus
- ECharts
- Axios
- Day.js

Frontend should use composition API and single-file components.

### Backend

Use:

- Python 3.11+
- FastAPI
- Pydantic v2
- Uvicorn
- SQLAlchemy 2.x
- Alembic
- SQLite for local development
- PostgreSQL-ready configuration for future deployment
- python-multipart for file upload
- Pillow or OpenCV only if image metadata or preview processing is needed

### Optional but useful

- Ruff for Python linting
- Pytest for backend tests
- Vitest for frontend tests
- Docker Compose for local full-stack startup

---

## 6. Preferred repository structure

Create or maintain a structure similar to:

```text
water-quality-platform/
├── CLAUDE.md
├── README.md
├── .env.example
├── docker-compose.yml
├── backend/
│   ├── README.md
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── app/
│   │   ├── main.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── constants.py
│   │   │   └── logging.py
│   │   ├── api/
│   │   │   ├── deps.py
│   │   │   └── v1/
│   │   │       ├── router.py
│   │   │       ├── health.py
│   │   │       ├── predictions.py
│   │   │       ├── dosage.py
│   │   │       ├── images.py
│   │   │       ├── datasets.py
│   │   │       └── model_status.py
│   │   ├── schemas/
│   │   │   ├── common.py
│   │   │   ├── water_quality.py
│   │   │   ├── prediction.py
│   │   │   ├── dosage.py
│   │   │   ├── image.py
│   │   │   └── dataset.py
│   │   ├── models/
│   │   │   ├── database.py
│   │   │   ├── sensor_record.py
│   │   │   ├── floc_image.py
│   │   │   └── operation_event.py
│   │   ├── services/
│   │   │   ├── mock_models/
│   │   │   │   ├── turbidity_model.py
│   │   │   │   ├── dosage_optimizer.py
│   │   │   │   └── floc_image_model.py
│   │   │   ├── prediction_service.py
│   │   │   ├── dosage_service.py
│   │   │   ├── image_service.py
│   │   │   └── dataset_service.py
│   │   ├── repositories/
│   │   │   ├── sensor_repository.py
│   │   │   ├── image_repository.py
│   │   │   └── event_repository.py
│   │   └── tests/
│   │       ├── test_health.py
│   │       ├── test_predictions.py
│   │       └── test_dosage.py
│   └── storage/
│       └── uploads/
├── frontend/
│   ├── README.md
│   ├── package.json
│   ├── index.html
│   ├── vite.config.ts
│   ├── src/
│   │   ├── main.ts
│   │   ├── App.vue
│   │   ├── router/
│   │   │   └── index.ts
│   │   ├── stores/
│   │   │   ├── app.ts
│   │   │   └── prediction.ts
│   │   ├── api/
│   │   │   ├── http.ts
│   │   │   ├── predictions.ts
│   │   │   ├── dosage.ts
│   │   │   ├── images.ts
│   │   │   └── datasets.ts
│   │   ├── types/
│   │   │   ├── waterQuality.ts
│   │   │   ├── prediction.ts
│   │   │   ├── dosage.ts
│   │   │   └── image.ts
│   │   ├── layouts/
│   │   │   └── MainLayout.vue
│   │   ├── views/
│   │   │   ├── DashboardView.vue
│   │   │   ├── TurbidityPredictionView.vue
│   │   │   ├── DosageRecommendationView.vue
│   │   │   ├── FlocImageAssessmentView.vue
│   │   │   ├── DataManagementView.vue
│   │   │   ├── DatasetSchemaView.vue
│   │   │   ├── ModelStatusView.vue
│   │   │   └── SettingsView.vue
│   │   ├── components/
│   │   │   ├── common/
│   │   │   ├── charts/
│   │   │   ├── forms/
│   │   │   └── domain/
│   │   └── assets/
│   └── tests/
└── docs/
    ├── api-contract.md
    ├── data-dictionary.md
    └── data-collection-requirements.md
```

If the repository already has a different but reasonable structure, do not blindly rewrite everything. Adapt to the existing structure.

---

## 7. Main frontend pages

Create the following pages.

### 7.1 Dashboard

Route:

```text
/
```

Purpose:

Show a high-level overview of the system.

Content:

- Project title: 水质混凝投药与矾花图像预测平台
- Cards for three core functions:
  - 出水浊度预测
  - 加药量推荐
  - 矾花图像评估
- Mock trend chart for:
  - 原水浊度
  - 投药量
  - 预测出水浊度
  - 实际出水浊度
- Data quality summary cards:
  - 今日记录数
  - 图片数量
  - 异常事件数
  - 模型状态
- Warning banner:
  - 当前系统为算法辅助决策原型，不直接控制投药设备。

### 7.2 Turbidity prediction page

Route:

```text
/prediction/turbidity
```

Purpose:

Input water-quality parameters and coagulant dosage. Return predicted lag-aligned effluent turbidity.

Form fields:

- sample_time
- raw_turbidity
- raw_temperature
- raw_ph
- flow_rate
- coagulant_dosage
- optional:
  - conductivity
  - alkalinity
  - coagulant_type
  - coagulant_concentration

Output:

- predicted_effluent_turbidity
- target_time = sample_time + 48 min
- confidence_level or uncertainty_range
- risk_level
- explanation_items
- warning if input values are out of normal range

### 7.3 Dosage recommendation page

Route:

```text
/recommendation/dosage
```

Purpose:

Input current water-quality parameters and target effluent turbidity. Return a recommended coagulant dosage.

Form fields:

- sample_time
- raw_turbidity
- raw_temperature
- raw_ph
- flow_rate
- target_effluent_turbidity
- min_dosage
- max_dosage
- dosage_step
- safety_margin

Output:

- recommended_dosage
- predicted_effluent_turbidity_under_recommended_dose
- target_time = sample_time + 48 min
- candidate_dosage_curve
- safety_margin_used
- risk_level
- message:
  - 推荐结果仅用于辅助决策，需结合现场工况和运行人员经验。

### 7.4 Floc image assessment page

Route:

```text
/assessment/floc-image
```

Purpose:

Upload or select a floc image and return a mock assessment.

Input:

- image file upload
- image_time
- camera_id
- camera_position
- optional water-quality context:
  - raw_turbidity
  - raw_temperature
  - raw_ph
  - flow_rate
  - coagulant_dosage

Output:

- preview image
- image_quality_score
- floc_state:
  - 偏小
  - 适中
  - 偏散
  - 偏大
  - 疑似过量
  - 图像质量不足
- predicted_effluent_turbidity
- target_time = image_time + 24 min
- risk_level
- mock visual feature cards:
  - 矾花数量
  - 平均面积
  - 纹理复杂度
  - 图像清晰度

### 7.5 Data management page

Route:

```text
/data/management
```

Purpose:

Show mock datasets and data-import structure.

Sections:

- Sensor data table
- Floc image metadata table
- Operation event log table
- Lab check data table
- Import buttons, disabled or mock only
- Export template buttons, mock only

### 7.6 Dataset schema page

Route:

```text
/data/schema
```

Purpose:

Display data tables and fields needed by the project.

Include tabs:

- sensor_raw
- floc_image_raw
- operation_event_log
- water_quality_lab_check
- floc_image_features
- train_tabular_forward
- train_image_forward
- train_multimodal

This page is important because the current project stage is data-collection planning.

### 7.7 Model status page

Route:

```text
/model/status
```

Purpose:

Show mock model registry and status.

Models:

- tabular_turbidity_mock_v1
- dosage_optimizer_mock_v1
- floc_image_mock_v1
- multimodal_fusion_placeholder_v1

Fields:

- model_name
- model_type
- status
- version
- last_updated
- input_schema
- output_schema
- notes

### 7.8 Settings page

Route:

```text
/settings
```

Purpose:

Show configurable constants and system settings.

Settings:

- floc_lag_minutes = 24
- effluent_lag_minutes = 48
- default_image_sampling_minutes = 5
- abnormal_image_sampling_minutes = 1
- default_safety_margin
- API base URL

These settings can initially be read-only.

---

## 8. Backend API design

Use prefix:

```text
/api/v1
```

### 8.1 Health check

```http
GET /api/v1/health
```

Response:

```json
{
  "status": "ok",
  "service": "water-quality-platform-api",
  "version": "0.1.0"
}
```

### 8.2 Predict effluent turbidity

```http
POST /api/v1/predictions/effluent-turbidity
```

Request:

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

Response:

```json
{
  "sample_time": "2026-01-01T01:00:00",
  "target_time": "2026-01-01T01:48:00",
  "predicted_effluent_turbidity": 0.42,
  "uncertainty_range": [0.34, 0.55],
  "risk_level": "low",
  "model_name": "tabular_turbidity_mock_v1",
  "explanation_items": [
    {
      "feature": "raw_turbidity",
      "effect": "原水浊度较高，预测出水浊度上升"
    },
    {
      "feature": "coagulant_dosage",
      "effect": "投药量增加，预测出水浊度下降"
    }
  ]
}
```

### 8.3 Recommend dosage

```http
POST /api/v1/dosage/recommendation
```

Request:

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

Response:

```json
{
  "sample_time": "2026-01-01T01:00:00",
  "target_time": "2026-01-01T01:48:00",
  "recommended_dosage": 21.0,
  "predicted_effluent_turbidity": 0.45,
  "target_effluent_turbidity": 0.5,
  "safety_margin": 0.05,
  "risk_level": "low",
  "candidate_curve": [
    {
      "dosage": 18.0,
      "predicted_effluent_turbidity": 0.61
    },
    {
      "dosage": 19.0,
      "predicted_effluent_turbidity": 0.56
    },
    {
      "dosage": 20.0,
      "predicted_effluent_turbidity": 0.51
    },
    {
      "dosage": 21.0,
      "predicted_effluent_turbidity": 0.45
    }
  ],
  "model_name": "dosage_optimizer_mock_v1",
  "message": "推荐结果仅用于辅助决策，不直接控制投药设备。"
}
```

### 8.4 Assess floc image

```http
POST /api/v1/images/floc-assessment
```

Use multipart form data.

Fields:

- file
- image_time
- camera_id
- camera_position
- optional raw_turbidity
- optional raw_temperature
- optional raw_ph
- optional flow_rate
- optional coagulant_dosage

Response:

```json
{
  "image_id": "mock-image-id",
  "image_time": "2026-01-01T01:24:00",
  "target_time": "2026-01-01T01:48:00",
  "image_quality_score": 0.92,
  "floc_state": "适中",
  "predicted_effluent_turbidity": 0.43,
  "risk_level": "low",
  "features": {
    "floc_count": 128,
    "mean_area": 34.6,
    "texture_entropy": 0.72,
    "blur_score": 0.11
  },
  "model_name": "floc_image_mock_v1"
}
```

### 8.5 Dataset schema

```http
GET /api/v1/datasets/schema
```

Return table definitions for:

- sensor_raw
- floc_image_raw
- operation_event_log
- water_quality_lab_check
- floc_image_features
- train_tabular_forward
- train_image_forward
- train_multimodal

### 8.6 Mock sensor records

```http
GET /api/v1/datasets/mock/sensor-records
```

Query parameters:

- limit
- start_time
- end_time

Return mock table data.

### 8.7 Model status

```http
GET /api/v1/models/status
```

Return a list of mock models and status.

---

## 9. Domain schemas

### 9.1 WaterQualityInput

Fields:

```text
sample_time: datetime
raw_turbidity: float
raw_temperature: float
raw_ph: float
flow_rate: float
coagulant_dosage: float | null
conductivity: float | null
alkalinity: float | null
coagulant_type: string | null
coagulant_concentration: float | null
```

Validation:

- raw_turbidity >= 0
- 0 <= raw_ph <= 14
- raw_temperature should allow practical water-temperature range, e.g. 0 to 40
- flow_rate >= 0
- coagulant_dosage >= 0

### 9.2 TurbidityPredictionResponse

Fields:

```text
sample_time: datetime
target_time: datetime
predicted_effluent_turbidity: float
uncertainty_range: tuple[float, float]
risk_level: "low" | "medium" | "high" | "unknown"
model_name: string
explanation_items: list
```

### 9.3 DosageRecommendationRequest

Fields:

```text
sample_time: datetime
raw_turbidity: float
raw_temperature: float
raw_ph: float
flow_rate: float
target_effluent_turbidity: float
min_dosage: float
max_dosage: float
dosage_step: float
safety_margin: float
```

Validation:

- min_dosage >= 0
- max_dosage > min_dosage
- dosage_step > 0
- target_effluent_turbidity > 0
- safety_margin >= 0

### 9.4 FlocImageAssessmentResponse

Fields:

```text
image_id: string
image_time: datetime
target_time: datetime
image_quality_score: float
floc_state: string
predicted_effluent_turbidity: float
risk_level: string
features: object
model_name: string
```

---

## 10. Mock model behavior

Mock models should be deterministic enough for UI testing but not presented as real models.

### 10.1 Effluent turbidity mock

Create a simple function that uses:

- raw_turbidity
- raw_ph
- raw_temperature
- flow_rate
- coagulant_dosage

Expected behavior:

- Higher raw turbidity should generally increase predicted effluent turbidity.
- Higher dosage should generally reduce predicted effluent turbidity up to a reasonable point.
- Very low or very high pH should increase risk.
- Very low temperature should slightly increase risk.
- Use clipping to keep outputs in a realistic positive range.

Return:

- predicted_effluent_turbidity
- uncertainty_range
- risk_level
- explanation_items

### 10.2 Dosage optimizer mock

Use the effluent turbidity mock model as the forward model.

Algorithm:

```text
for dose in candidate doses from min_dosage to max_dosage:
    predict effluent turbidity
    if prediction <= target_effluent_turbidity - safety_margin:
        return this dose
```

If no dose satisfies the target:

- return max_dosage
- risk_level = high
- message explaining that the target may not be achievable under given constraints

### 10.3 Floc image mock

For now, do not perform real computer vision.

Use image metadata and optional random-seeded values to return:

- image_quality_score
- floc_state
- predicted_effluent_turbidity
- mock feature values

Make output deterministic based on file name or file size if convenient.

Clearly label the model as mock.

---

## 11. Data table definitions to show in UI

### 11.1 sensor_raw

Fields:

```text
timestamp
raw_turbidity
raw_temperature
raw_ph
flow_rate
coagulant_dosage
effluent_turbidity
conductivity
alkalinity
color
cod_mn
toc
uv254
coagulant_type
coagulant_concentration
aid_dosage
device_status
remark
```

### 11.2 floc_image_raw

Fields:

```text
image_id
image_time
image_path
camera_id
camera_position
process_position
width
height
exposure
white_balance
light_status
quality_label
remark
```

### 11.3 operation_event_log

Fields:

```text
event_time
event_type
event_description
operator_action
affected_device
affected_process
operator
remark
```

### 11.4 water_quality_lab_check

Fields:

```text
sample_time
lab_turbidity
lab_ph
lab_temperature
alkalinity
conductivity
cod_mn
toc
uv254
color
algae_count
remark
```

### 11.5 floc_image_features

Fields:

```text
image_id
image_time
floc_count
mean_area
median_area
p90_area
p95_area
mean_diameter
circularity_mean
edge_density
texture_entropy
texture_contrast
brightness_mean
brightness_std
blur_score
overexposure_score
quality_score
embedding_001 ... embedding_512
```

### 11.6 train_tabular_forward

Purpose:

```text
water-quality parameters + dosage at t -> effluent turbidity at t + 48 min
```

Fields:

```text
sample_time
target_time
raw_turbidity_t
raw_temperature_t
raw_ph_t
flow_rate_t
coagulant_dosage_t
rolling_features
target_effluent_turbidity
```

### 11.7 train_image_forward

Purpose:

```text
floc image at tau -> effluent turbidity at tau + 24 min
```

Fields:

```text
image_id
image_time
target_time
image_path
image_features
target_effluent_turbidity
```

### 11.8 train_multimodal

Purpose:

```text
water-quality + dosage at t + floc image at t + 24 min -> effluent turbidity at t + 48 min
```

Fields:

```text
base_time
image_time
target_time
sensor_features_at_base_time
dosage_features_at_base_time
image_id
image_features
target_effluent_turbidity
```

---

## 12. UI and UX requirements

Use a clean, engineering-oriented dashboard style.

Preferred UI tone:

- professional
- clear
- not flashy
- suitable for water-plant operators and project reviewers

Use Chinese labels.

Suggested navigation:

```text
首页看板
出水浊度预测
加药量推荐
矾花图像评估
数据管理
字段与数据集
模型状态
系统设置
```

Important UI text:

```text
本系统当前为算法原型，仅用于辅助决策，不直接控制投药设备。
```

Show lag logic somewhere visible:

```text
投药时刻 t
矾花图像 t + 24 min
出水浊度 t + 48 min
```

### Visual components

Use ECharts for:

- turbidity trend
- dosage trend
- candidate dosage curve
- model status or data quality summary

Use Element Plus for:

- forms
- tables
- cards
- upload component
- tabs
- alerts
- descriptions

---

## 13. API client behavior

Frontend API files should be thin wrappers around Axios.

Create:

```text
frontend/src/api/http.ts
frontend/src/api/predictions.ts
frontend/src/api/dosage.ts
frontend/src/api/images.ts
frontend/src/api/datasets.ts
```

Use environment variable:

```text
VITE_API_BASE_URL=http://localhost:8000
```

Display friendly error messages when API calls fail.

Do not silently swallow errors.

---

## 14. Backend implementation rules

### 14.1 FastAPI structure

- Create app in `backend/app/main.py`
- Use router prefix `/api/v1`
- Add CORS middleware for local frontend development
- Add basic health check
- Use Pydantic response models
- Keep business logic in services, not routes
- Keep mock models in `services/mock_models`

### 14.2 Configuration

Use environment variables with sensible defaults:

```text
APP_NAME
APP_VERSION
ENVIRONMENT
DATABASE_URL
UPLOAD_DIR
CORS_ORIGINS
FLOC_LAG_MINUTES
EFFLUENT_LAG_MINUTES
```

### 14.3 File upload

For floc image upload:

- Validate file extension
- Save to local upload directory
- Return image_id
- Do not store image binary in DB
- Limit max file size if practical
- Accept jpg, jpeg, png, webp

### 14.4 Database

For the initial skeleton, the app can work without requiring a database connection for predictions.

If adding database models, keep them simple and migration-ready.

Use SQLAlchemy models for:

- SensorRecord
- FlocImage
- OperationEvent

Do not block the core demo if DB is not configured.

---

## 15. Testing expectations

Add minimal tests.

Backend tests:

- health endpoint returns ok
- turbidity prediction endpoint returns target_time = sample_time + 48 min
- dosage recommendation endpoint returns a dosage within min/max
- floc image assessment endpoint accepts a small test image or mocked file

Frontend tests are optional at this stage, but keep code testable.

---

## 16. README expectations

Create a root `README.md` that includes:

- Project overview
- Tech stack
- How to start backend
- How to start frontend
- Main routes
- Mock model note
- Domain lag relationship
- Next steps

Example commands:

```bash
cd backend
uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend
npm install
npm run dev
```

If Docker Compose is added:

```bash
docker compose up --build
```

---

## 17. Development workflow for Claude Code

When implementing this project, work in this order:

1. Inspect current repository.
2. Do not delete existing user files unless clearly obsolete and confirmed.
3. Create or update backend FastAPI skeleton.
4. Create or update frontend Vue skeleton.
5. Implement mock API endpoints.
6. Implement frontend pages that consume mock APIs.
7. Add README and environment examples.
8. Add simple tests where practical.
9. Run formatting and basic checks if available.
10. Summarize what was created and how to run it.

Before making major structural changes, briefly explain the intended structure.

---

## 18. Coding style

### Python

- Use type hints.
- Use Pydantic models for request and response validation.
- Prefer small functions and clear service classes.
- Keep route handlers thin.
- Use snake_case for Python identifiers.
- Avoid global mutable state except simple constants.

### TypeScript and Vue

- Use TypeScript.
- Use Vue 3 composition API.
- Use PascalCase for components.
- Use camelCase for variables.
- Use clear domain types in `src/types`.
- Keep API calls in `src/api`.
- Avoid putting large business logic directly in Vue templates.

### Comments

Comment domain-specific logic, especially:

- lag alignment
- target_time calculation
- mock model assumptions
- dosage search logic
- safety warning behavior

Do not over-comment obvious syntax.

---

## 19. Safety and product constraints

This system is decision support only.

Always show warnings around dosage recommendations:

```text
推荐加药量仅用于辅助决策，需结合现场工况、运行规程和专业人员判断，不应直接用于自动控制投药设备。
```

Do not create UI wording that suggests the system can replace operators.

Do not create an automatic-control button.

Do not create “一键下发投药量” or similar functionality.

Allowed wording:

- 推荐加药量
- 辅助决策
- 建议值
- 风险等级
- 需人工确认

Not allowed wording:

- 自动控制
- 自动下发
- 替代人工
- 保证达标
- 必然节药

---

## 20. Acceptance criteria

The framework is acceptable when:

1. Backend starts locally with FastAPI.
2. Frontend starts locally with Vite.
3. Dashboard page is available.
4. Turbidity prediction page can submit form and show mock result.
5. Dosage recommendation page can submit form and show recommended dose plus candidate curve.
6. Floc image assessment page can upload an image and show mock assessment.
7. Data schema page lists the planned data tables and fields.
8. Model status page lists mock models.
9. API contracts are clean and documented.
10. Lag logic is implemented consistently:
    - turbidity prediction target time = sample_time + 48 min
    - dosage recommendation target time = sample_time + 48 min
    - floc image assessment target time = image_time + 24 min
11. UI clearly states that outputs are for decision support only.
12. README explains how to run frontend and backend.

---

## 21. Future extension points

Keep the architecture ready for future work:

1. Replace mock turbidity model with real LightGBM/CatBoost model.
2. Replace mock dosage optimizer with forward-model-based candidate dosage search.
3. Replace mock floc image model with CNN or image-feature model.
4. Add real data import and validation.
5. Add image-feature extraction pipeline.
6. Add model registry and model version management.
7. Add historical trend analysis.
8. Add user roles and audit logs.
9. Add deployment configuration.
10. Add shadow-running evaluation for dosage recommendation.

---

## 22. Final reminder

The current deliverable is a website framework and API skeleton.

Prioritize:

```text
clear architecture
clean API contracts
domain-correct lag logic
good mock data
usable pages
easy future model replacement
```

Do not prioritize:

```text
real machine-learning training
complex database design
closed-loop hardware control
overly decorative UI
unverified performance claims
```
