# 水质二期服务联调交接与部署说明

本包交给整体平台开发同事，用于部署二期 Python 服务、替换一期算法调用，并对接矾花抽帧链路。Java 转发、平台页面及平台调度由接收方实施。历史数据不删除。本包提供当前代码和在用模型，不代表所有规划中的平台适配已实现。

本文件为交付入口，包根目录 `START_HERE.md` 内容相同。实际接口以包内 `docs/integration/openapi-current.json` 为准；`phase2-replacement-plan.md` 和 `development-checklist.md` 是设计及待办背景，不是已实现接口承诺。

## 包含什么

- `backend/`：完整 Python 后端源码、测试、脚本、联调依赖版本和预置 `.env`。
- `backend/storage/models/`：4 个在用任务模型、关联辅助模型、注册表及激活映射。无须先训练或手动激活即可调用。版本、特征、摘要见 `MANIFEST.json`。
- `frontend/`：现有独立 Vue demo 源码，供参考和手动演示；它不是整体平台的前端源码。
- `scripts/`：抽帧源码、构建及部署验证脚本。
- `frame_tools/`：Win7 抽帧客户端与 Win10 接收端的完整离线 ZIP 和说明。
- `docs/integration/`：当前接口、OpenAPI、一期差异、抽帧协议、计划背景及自测报告。

不包含 `.git`、虚拟环境、node_modules、现场地址/账号、原始水质表、原始图片和视频、运行数据库或历史报警。模型的指标、特征和配置保留，逐条测试散点不随包携带；模型详情散点图为空是正常现象。模型是可信来源的 joblib 文件，仅加载本交付包，不接收陌生模型文件。

本次不包含 Java 和整体平台前端的修改代码，也不是水厂断网安装包。联调安装依赖需要网络。抽帧两个 complete 包自带运行环境，和后端 Python 环境相互独立。

## 后端部署

建议使用 Python 3.12 64 位独立虚拟环境。包内直接依赖固定为构建时安装版本，避免新装时任意升级模型依赖；传递依赖仍由 pip 解析，并非跨平台全量锁文件。随包模型不需要 GPU、CUDA 或 PyTorch。

### Windows 10 64 位

安装 Python 3.12 x64，在解压后的 `water_quality_phase2` 目录打开 PowerShell：

```powershell
py -3.12 -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-integration.txt
backend/.venv/Scripts/python.exe scripts/delivery/verify_package.py
backend/.venv/Scripts/python.exe backend/scripts/check_delivery.py
scripts/delivery/start_backend.bat
```

不需要激活 PowerShell 虚拟环境，不需要调整执行策略。若没有 `py` 启动器，用已安装的 Python 3.12 完整路径替代第一行的 `py -3.12`。依赖 DLL 加载失败时保留完整错误，核对 Python 位数与系统运行库，不要通过删除模型绕过。

### Linux

在包根目录执行；Python 3.12、venv 支持应提前安装，LightGBM 需要系统 OpenMP 运行库（Ubuntu/Debian 通常为 `libgomp1`）：

```bash
python3.12 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-integration.txt
backend/.venv/bin/python scripts/delivery/verify_package.py
backend/.venv/bin/python backend/scripts/check_delivery.py
bash scripts/delivery/start_backend.sh
```

`verify_package.py` 只校验随包文件大小和 SHA256，请在改配置或运行服务之前执行。运行后新增的日志和数据不在发布清单中，修改随包文件会导致校验提示。

`check_delivery.py` 使用临时目录和合成输入测试真实模型，不启动服务器、不训练、不更改激活状态、不写入现有运行数据库。图片为生成的测试纹理，不是水厂样本；通过只表示依赖、模型加载和接口链路可用，不表示预测准确率达标。

两个启动脚本都会切换到 `backend` 工作目录；不要在其他目录直接运行 uvicorn，部分数据路径相对工作目录。默认监听 `0.0.0.0:8000`，终端保持打开；关闭终端或按 Ctrl+C 会停止服务。可设置环境变量 `BACKEND_PORT` 改端口，demo 代理地址也需相应修改。脚本没有配置系统服务、开机自启或崩溃自动拉起。

### 配置和验收地址

修改 `backend/.env`，不要修改模型路径：

| 配置 | 默认值及用途 |
| --- | --- |
| UPLOAD_DIR | `storage/uploads`，算法收到的图片另存于此；可改成有写权限的绝对目录 |
| CORS_ORIGINS | demo 的 localhost/127.0.0.1:5173；浏览器直连后端才需增加实际前端 origin，Java 服务间请求不受 CORS 限制 |
| SHADOW_WORKER_ENABLED | 联调包为 `false`，禁用 demo 后台影子推理工作进程；不等于禁用所有 runtime API 或预测留存 |
| VIDEO_SOURCE_DIRS | `storage/floc_videos`，后端视频浏览白名单；独立 Win7 抽帧无需使用此目录 |

配置后重启服务。联调包未复制本机 runtime 配置，PAC 默认浓度为 0.294 kg/L；推荐调用可显式传 `coagulant_concentration`，或通过现有 `/api/v1/runtime/config` 查看/设置 `pac_concentration_kg_per_l`。不能把 demo 默认投药指标 35 当作现场实测值。

- 健康：`http://服务器IP:8000/api/v1/health`。
- 模型列表：`http://服务器IP:8000/api/v1/models/status`，4 个 slots 均应有 active。
- Swagger：`http://服务器IP:8000/docs`，当前静态资源来自外部 CDN，有网联调使用；离线现场不能依赖它。
- OpenAPI：`http://服务器IP:8000/openapi.json`，与包内快照一致。

模型状态只是注册状态，真实加载检查应运行 `check_delivery.py`。现有接口没有独立认证机制，只用于受控联调网，不能直接暴露公网；正式访问控制由整体平台承接。清洗、训练、删除、激活等接口有副作用，不能批量试调用。

## 可选 demo 前端

整体平台同事只调 Python 不需要启动此部分。需要演示时，安装 Node.js 22 LTS，在另一个终端进入 `frontend`：

```bash
npm ci
npm run dev -- --host 0.0.0.0 --port 5173 --strictPort
```

浏览器访问 `http://服务器IP:5173`。默认 Vite 将 `/api` 转发至同机 `localhost:8000`。后端改端口时需修改 `frontend/vite.config.ts` 的 proxy.target，或配置实际 API 地址并处理 CORS。`npm run build` 只生成静态文件，不自动配置正式平台路由和反向代理。

本包不带历史表格；数据中心和训练集为空是预期。`/datasets/mock/sensor-records` 在缺历史时可返回模拟数据，不能作为现场实测数据交付。

## 同事需要替换的主要调用

Java 外层 `Result` 可保留，Python 直接返回业务对象，不额外加 `result`。原平台浏览器仍读取 Java 的 `data.result`。算法地址使用8000，不是5173，也不是抽帧接收8765。

| 原 Java 入口（省略 /waterbiz） | 本包 Python 对应 | 改动 |
| --- | --- | --- |
| `/ai/health` | `GET /api/v1/health` | 健康路径改变 |
| `/ai/models/health`、`/ai/models/info` | `GET /api/v1/models/status` | 按4个任务 slots 展示在用模型 |
| `/ai/predict/forward` | `POST /api/v1/predictions/effluent-turbidity` | raw_temp→raw_temperature，flow→flow_rate，新增sample_time；pac必须先核实单位再映射 |
| `/ai/predict/inverse`、`/ai/predict/search` | `POST /api/v1/dosage/recommendation` | 合并推荐页面；主结果recommended_dosage为kg/kt，候选曲线candidate_curve |
| 新增多模态业务 | `POST /api/v1/multimodal/predict` | multipart图片与水质；时间由平台先核对 |
| `/ai/train/model-versions` | `GET /api/v1/training/experiments` | 按experiment_id显示版本 |
| `/ai/models/reload` | `POST /api/v1/training/experiments/{experiment_id}/activate` | 人工明确选择版本启用，不自动启用训练新模型 |

完整23项旧入口处理见 `docs/integration/phase2-replacement-plan.md`。不存在等价API的项目不能机械改URL，例如旧训练任务进度、取消任务、版本备份。不要把 shadow 推理任务接口当训练任务接口。

前端删除一期分位数、达标概率和旧反向区间展示；二期预测值字段为 `predicted_effluent_turbidity`。当前 `uncertainty_range` 只是测试RMSE区间，不是一期分位数，不需展示。保留全部一期历史，区分一期与二期来源。

实际出水继续存平台作为标签，不作为平台预测请求输入。原水浊度不要误映射为出水浊度。已知温度源全0时，由平台从真实补表取值再传入；本包预测API不会自动查询甲方温度表。

## 调用示例和关键边界

以下时间是北京时间，测试数值是人为构造。请求样例也在 `scripts/delivery/examples/` 中。

### 出水预测

`POST /api/v1/predictions/effluent-turbidity`，Content-Type为application/json：

```json
{
  "sample_time": "2026-11-18T10:35:58+08:00",
  "raw_turbidity": 6.5,
  "raw_temperature": 27.0,
  "raw_ph": 7.9,
  "flow_rate": 1626.0,
  "coagulant_dosage_kg_per_kt": 42.0
}
```

返回预测值、sample_time、target_time、model_name等；目标时刻是11:23:58。5项数值即可使用随包基础模型，无需历史数据。当前旧兼容Schema仍允许 `current_effluent_turbidity` 并可选用辅助模型，平台不要传它；正式删除该兼容字段尚未实现。

### 加药推荐

`POST /api/v1/dosage/recommendation`：

```json
{
  "sample_time": "2026-11-18T11:02:00+08:00",
  "raw_turbidity": 6.5,
  "raw_temperature": 27.0,
  "raw_ph": 7.9,
  "flow_rate": 1626.0,
  "target_effluent_turbidity": 0.3,
  "min_dosage": 5.0,
  "max_dosage": 60.0,
  "dosage_step": 1.0,
  "safety_margin": 0.05,
  "coagulant_concentration": 0.294
}
```

`dosage_step`是kg/kt搜索间距；安全裕度是NTU，筛选标准为预测≤目标减裕度。平台需保证流量>0、裕度<目标、步长合理，不能传极小步长造成海量候选。

返回 `recommended_dosage`（kg/kt）和 `equivalent_pump_rate_lpm`（dm³/min，数值等于L/min），后者是推荐参考值，不是设备实测。公式：`剂量 = 泵流量 × 60 × 浓度 × 1000 / 处理流量`；例4 dm³/min、0.294 kg/L、1680 m³/h→42 kg/kt。前端只控制显示小数，不重复换算。

**本包旧推荐API尚未提供结构化 recommendation_status**：无可行候选仍可能返回上限并附message；`dose_sensitive=false`表示依据不足。联调展示必须同时检查 `dose_sensitive` 和候选是否满足目标减裕度；任一不满足，显示无法给出有效推荐，不把返回的边界数值展示成正常建议。严格的结构化拒绝状态属于后续接口改造，不能宣称已完成。当前输出仅供人工参考，不控制设备，不承诺节药。

### 多模态与图像

`POST /api/v1/multimodal/predict`为multipart/form-data，不是JSON：字段 `file`、`sample_time`、上述5项数值。示例图片实际采集于10:59:58，则匹配10:35:58水质，目标11:23:58。图片最多10MB，支持jpg/jpeg/png/webp。

当前API没有独立image_time入参，也不根据文件名或水印核验拍摄时间；返回image_time由sample_time+24推算。平台必须用抽帧JSON中的captured_at核对；水质匹配偏差≤60秒时记录真实偏差，不能把推算时间当成实测时间。超差、缺图、冲突不调用。真实图片时间入参与核验是后续改造，不在本包冒充已完成。

图片质量不合格可能返回HTTP200，但 `prediction_status=invalid_image`、预测值为空；必须检查业务状态。独立 `POST /api/v1/images/floc-assessment` 仍保留，字段为file/image_time，平台主流程直接用多模态的共用图像结果，不必再调用一次。

完整响应字段见OpenAPI及 `current-api.md`。HTTP422为请求校验错误，400常见于模型/业务输入问题，500为服务异常。错误体通常为 `detail`，不是统一Java Result。预测API仍有本地runtime留存副作用，失败会被忽略；HTTP200不证明平台或本地留存成功，平台应独立保存输入和结果并去重。禁用SHADOW_WORKER不能关闭这些调用副作用。

## 抽帧程序如何一起使用

1. Win7 SP1 x64视频电脑解压 `frame_tools/floc_frame_client_win7_complete.zip`。
2. 编辑解压后的 `floc_frame_client/client_config.json`：video_dir为视频目录，server_url为`http://照片服务器IP:8765`。不要填写算法服务8000地址，也不要增加路径前缀。
3. Win10照片服务器解压 `frame_tools/floc_frame_receiver_win10_complete.zip`。
4. 编辑 `floc_frame_receiver/server_config.json` 的save_dir。运行check_receiver.bat，按需管理员运行open_receiver_firewall.bat，再运行start_receiver.bat。
5. 视频端运行check_client.bat再运行start_client.bat。窗口保持打开。收到文件后运行verify_receiver.bat。

视频在Win7本机抽帧，仅上传JPEG和元数据；时间采用文件名起始时间+实际解码帧偏移，不读取错误水印、不新加水印。默认每5分钟抽帧并额外取尾帧，等待视频稳定后处理。程序不删除原视频，也不自动清理缓存/照片。

接收目录中 `images/日期/*.jpg` 与同名 `.json` 必须一起保留；包括captured_at、water_time、target_time、源视频、帧偏移、摘要。接收端与算法后端是两个独立服务，接收成功不等于自动预测：平台同事需登记接收完成的图片，按时间找到水质，然后把图片二进制及水质发到多模态API。文件不在算法主机时不能直接传平台本地路径。

按每小时视频最新有效尾帧做一次新预测，其余图保留训练；目标时间已过则仅归档，重传不重复报警。这是平台需要实现的调度规则，不是本包抽帧客户端已自动完成的动作。接收端上限20MB、算法图片上限10MB，超过10MB的图片保留原图并报告，不能自动覆盖压缩原图。

抽帧两端完整包已包含Python/FFmpeg所需文件；Linux侧测试不能替代Win7/Win10实机验证。第三方来源、摘要、许可证见各包THIRD_PARTY.md。协议详见 `docs/integration/frame-integration.md`。无网带回数据可用export_receiver.bat及后端import_floc_bundle.py，但这不是平台自动登记接口。

## 清洗训练和剩余改造范围

本包已包含清洗、训练和人工启用代码，但未附训练原始数据，部署后可推理，不能直接点击训练就生成新模型。数据接入仍需同事提供平台快照并适配现有表结构。

- 清洗：POST `/api/v1/pipeline/run`，GET `/api/v1/pipeline/status`，当前依赖本地登记的表格，非平台数据库连接器。
- 图像训练处理：`/api/v1/image-pipeline/run`及status；`/api/v1/pipeline/floc-images`为501占位，不要使用。
- 训练：POST `/api/v1/training/experiments`目前同步返回，不能按旧taskId轮询，也不能超时后盲目重试。
- 版本：GET experiments及详情；POST `{experiment_id}/activate`人工启用。训练本身不自动激活。
- 平台输入输出留存、报警、人工动作、调度由平台接管；本包现有runtime/shadow是demo能力，不是已连通的平台数据服务。

后续需要接口方继续补齐的功能：纯计算留存开关、正式移除辅助出水字段、推荐结构化失效状态、真实图片时间入参、平台快照清洗及异步训练任务。平台替换不能只改服务IP，也不能声称本包已经实现这些目标。保留一期数据，停用旧的随机结果生成/温度随机修改入口，不执行清库。

## 同事反馈问题时提供什么

提供压缩包文件名、MANIFEST创建时间、操作系统/Python版本、失败命令或接口路径、请求字段、HTTP状态及响应、后端完整报错。图片问题附同名元数据JSON和图片；不用提供账号密码。依赖安装错误与模型业务不敏感是不同问题，不能用伪造结果绕过。
