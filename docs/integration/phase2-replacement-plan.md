# 一期替换为二期的实施与交接方案

版本日期：2026年11月6日。面向整体平台Java、前端开发及二期Python服务维护人员。本次交付为实施方案，未修改平台代码、运行服务、数据库或模型。

## 已确认的业务边界

- 二期整体替换一期功能，不是仅替换两个预测接口。不删除任何原有数据、旧预测或训练记录，不以新结果覆盖旧记录。
- 沿用平台Vue前端→Java后端→Python服务的部署方式。二期独立前端只作demo，不要求原样搬入平台。
- 去掉一期分位数及达标概率；显示二期预测值。误差参考范围如展示，明确不是概率区间。
- 反向给药和剂量搜索合并为加药量推荐。主要结果为kg/kt；实际采集的泵流量与推荐换算的参考泵流量分开，均为dm³/min。浓度和处理流量可查看。
- 不可行或依据不足时提示操作人员，不把最大/最小候选剂量当正常建议。系统不控制投药设备。
- 训练完成只产生候选，人工确认后启用；不新增专门发布权限，沿用平台现有访问机制。保留启用记录及回退。
- 当前出水不作为出水模型输入，实际出水继续采集、保存，供评价及训练使用。
- 图片质量及特征处理并入多模态业务。小时视频尾帧预测、其余帧归档训练；抽帧程序是本次集成组成部分。

## 代码范围和现状证据

平台前端根目录：`simulation/customer_projects/simulation-zzwater`，水质模块为 `custom_modules/water_quality`。

Java后端根目录：`pfbiz-master`，水质代码主要在 `extend_water/src/main/java/com/example/extend`。

| 位置 | 已确认的行为 |
| --- | --- |
| controller/PredictForwardController.java | `/ai`入口转发给配置py.api.url的Python服务；JSON请求大多透传，返回用Result包装 |
| website/.../util/Result.java | 包装字段success、status、message、result、timestamp；不是单纯转发原始HTTP状态 |
| water_quality/api/Predict.ts、Reverse.ts、Search.ts、Model.ts | 前端预测、搜索、清洗、训练和版本管理实际调用路径 |
| views/Predict/components/PredictElDialog.vue、Reverse/components/ReverseDialog.vue | 前端读取data.result，并执行waterQualityModel.formulas的输出公式 |
| controller/IntegratedDataQueryController.java、mapper/IntegratedDataQueryMapper.xml | 看板及列表查询integrated_data，非实时调用算法取得所有历史结果 |
| service/impl/IntegratedDataQueryServiceImpl.java | 重算方法当前返回零处理量；另有手工随机改写预测、推荐及温度的方法 |

源码中的默认Python地址不是已验证的现场地址。本文依据源码调用关系整理，不需要先补一份旧接口文档；未能由源码确定的运行配置在末尾列明。

## 目标架构及责任

```text
水质与投药设备 → 整体平台原始数据存储
Win7视频电脑 → 本地抽帧 → Win10接收目录及元数据 → 平台图片登记
                                    ↓
平台调度与Java适配 → 二期Python校验及算法计算 → 平台结果留存
                                    ↓
平台前端展示、报警、人工操作记录、预测追踪
                                    ↓
实际出水到齐 → 对齐评价 → 版本化清洗数据 → 后台训练 → 人工启用
```

| 负责人 | 工作边界 |
| --- | --- |
| Java/平台后端同事 | 平台数据读取、调度、统一响应、结果存储/分页查询、报警及配置接入；算法URL和超时可配置 |
| 二期Python维护方 | 统一输入及时间校验、剂量换算、模型计算、结构化失败、数据集构建、后台训练、版本启用和状态查询 |
| 平台前端同事 | 页面合并、字段单位、状态展示、图片时间、训练任务与启用确认、日志及追踪页面 |
| 抽帧维护方与平台同事 | 客户端与接收程序、图片可靠落盘、时间/摘要校验、登记去重、尾帧任务触发 |

平台负责唯一的业务调度。二期本地runtime/shadow能力可复用为实现参考，但不可与平台重复触发同一轮正式预测或报警。Python当前预测接口会写本地runtime，图像接口会保存上传副本；需要在集成模式中消除或隔离这些副作用。

## 旧接口逐项处理

以下Java路径省略部署上下文`/waterbiz`。旧Python业务路径通常为`/api/v1`加Java路径去掉`/ai`后的部分；root及health分别是`/`和`/health`。实际映射以PredictForwardController为准。

“已有”只代表当前代码存在相应能力，不代表可不改字段直接替换。“待补齐”不包含在现有OpenAPI快照中。

| Java旧入口与方法 | 二期已有对应 | 替换处理 |
| --- | --- | --- |
| GET /ai/root、/ai/health | GET /api/v1/health | 保留平台健康入口；模型健康单独判断 |
| GET /ai/models/health、/ai/models/info | GET /api/v1/models/status | 整理任务槽位及当前模型，不照搬旧对象 |
| GET /ai/models/files | 实验详情与注册表 | 展示版本信息而非暴露服务器路径；按页面需要适配 |
| POST /ai/models/reload | POST /api/v1/training/experiments/{id}/activate | 改成人工选择具体模型启用，不把重载等同于发布最新文件 |
| POST /ai/predict/forward | POST /api/v1/predictions/effluent-turbidity | 参数/结果映射，增加采样时间；去掉分位数及概率 |
| POST /ai/predict/inverse | POST /api/v1/dosage/recommendation | 合并为推荐；不伪造旧inverse区间 |
| POST /ai/predict/search | 同上candidate_curve | 同一推荐页面展示曲线；网格点数改为可选步长配置 |
| POST /ai/predict/dose-indicator | 尚无确认的等价入口 | 控制器只见Map透传，调用方语义未核清；不能仅按名字认定为单位换算 |
| GET /ai/data/datasets | GET /api/v1/training/datasets及/datasets/files | 区分平台原始资料与训练数据集；统一列表结构 |
| GET /ai/data/datasets/columns | GET /api/v1/datasets/schema | 改为字段/单位/时间映射，不照搬一期单表目标列 |
| POST /ai/data/upload | POST /api/v1/datasets/files | multipart字段file；归档到平台并建立数据集引用 |
| POST /ai/data/clean | POST /api/v1/pipeline/run | 当前依赖本地表；待改平台快照及带任务ID的清洗 |
| GET /ai/train/params | GET /api/v1/training/algorithms及/training/datasets | 前端使用简单预设，不暴露全部底层参数 |
| POST /ai/train/start | POST /api/v1/training/experiments | 当前同步，必须补后台任务后才能满足旧进度轮询 |
| GET /ai/train/status/{taskId}、/ai/train/tasks | 暂无等价训练任务API | 待补任务状态、进度、错误、分页；不能拿shadow推理任务冒充训练任务 |
| DELETE /ai/train/tasks/{taskId} | 暂无等价API | 取消运行与删除历史分开；迁移不删除旧任务数据 |
| GET /ai/train/model-versions | GET /api/v1/training/experiments | 映射为版本列表，区分训练任务、模型版本与当前启用 |
| POST /ai/train/model-versions/backup | 当前无等价版本备份HTTP接口 | 设计不可变版本/备份；不把实验登记冒充已做完整备份 |
| POST /ai/train/model-versions/{backupId}/restore | 激活已有兼容实验 | 回退可用旧二期版本；一期joblib不能直接当二期模型装载 |
| DELETE /ai/train/model-versions/{backupId} | DELETE /api/v1/training/experiments/{id} | 语义不同且会删除产物；不自动迁移调用，当前启用版本禁止误删 |

不要求一期所有行为原样保留：分位数、概率、旧inverse页面按确认删除，其余功能由二期等价或明确改造后的能力接替。旧URL如暂保留兼容，内部只调用二期，不长期并行运行两套业务。

## 请求与返回的关键差异

| 一期字段 | 二期字段/处理 | 注意 |
| --- | --- | --- |
| raw_turbidity | raw_turbidity | 原水浊度，不得用实际出水回填 |
| raw_temp | raw_temperature | ℃ |
| raw_ph | raw_ph | 无量纲 |
| flow | flow_rate | m³/h，预测/推荐必须有效且>0 |
| pac | coagulant_dosage_kg_per_kt | 不可直接改名；核实旧pac是泵流量还是指标后转换 |
| 无明确采样时间字段 | sample_time | 平台数据实际采样时刻；不能统一用请求时间补历史记录 |
| target或target_turbidity | target_effluent_turbidity | 推荐的目标上限；不要混成出水预测必填输入 |
| turbidity_pred | predicted_effluent_turbidity | 展示预测值，附target_time及模型版本 |
| turbidity_q_low/high、prob_leq_target | 删除 | 不把RMSE区间改名冒充分位数 |
| pac_inv_pred/low/high | recommended_dosage及明确推荐状态 | 只展示有效推荐；旧反向区间删除 |
| grid_points | dosage_step | 不是直接同名替换；按统一剂量单位定义范围和步长 |

Java继续使用现有Result外层包装，Python返回业务对象，前端读取data.result；不要新增一层result。Java需明确传递Python的业务状态与错误，不能只看HTTP200。上传接口、备份note转query等现有特殊转发需逐一改造，不机械替换URL字符串。

二期现有预测结果缺少统一模型ID和预处理版本，需补齐。建议统一业务状态字段及单位，但具体新增字段属于待实现契约：出水/多模态区分ok、missing_input、invalid_image、model_unavailable、failed；推荐区分ok、infeasible、insufficient_evidence、invalid_input、failed。非有效推荐不返回可被误认为正常建议的数值。接口错误与结果保存失败分别留痕。

## 单位与公式

Python统一完成业务换算：`kg/kt = 泵流量(dm³/min) × 60 × 浓度(kg/L) × 1000 ÷ 处理流量(m³/h)`；反向换算得到推荐参考泵流量。dm³/min与L/min数值相同。

浓度沿用配置并保留生效时间；实际剂量、人工预设、推荐剂量分别存储。流量/浓度缺失或无效不能强算成0。旧PAC字段页面一处标mg/L、搜索页标dm³/min，标签并不能证明后端口径。

前端配置来自`getSystemConfig('waterQualityModel.formulas')`。已核实`valueFormat.precision`控制小数位，round/floor/ceil控制取舍，未指定取舍方式时按precision截断。这是展示格式，不应据此推断存在单位转换或模型修正。

`outputFormula`是另一个可执行表达式设置，实际内容仍需在联调环境核对。`main-master`中的SysConfigController提供`/sysConfig/sysConfigAll`和`/sysConfig/view`，SysConfig实体映射数据库`sys_config`，配置存于configValue；源码包没有附这些数据库值。无需再寻找同名配置文件或暂停方案：保留小数位格式，换算由Python统一处理，联调确认没有重复表达式即可。保存和评估使用原始数值，不使用前端格式化后的值。

## 温度补表规则

用户已确认现场采集的温度字段会全部为0，真实温度需要从其他表补入。对这个已知失效的数据源，0不能当作有效水温直接送入模型；原始0仍保留用于追溯。这不是对所有数据源一律规定0℃无效。

二期现有离线清洗`pipeline_service.load_temperature`读取日期/温度表，按日期关联到分钟水质，同一天共用该日温度；缺表或未匹配时留空，不随机补数。该能力不代表在线请求已自动查温度表。

集成时由平台提供温度补表记录或查询能力，适配模块记录实际采用值、来源、对应日期/测量时间和可用时间，线上线下保持同一口径。在线只能使用预测时已取得的记录，日终补录温度不能冒充当时已知。补录后可生成新版训练样本，不覆盖已发出的预测输入快照。

缺少真实补表温度时，按缺失输入提示并记录，不自动改用随机值或无限期沿用旧值。未来改为实时温度时按来源配置和生效时间切换。确切温度表字段及查询方式在平台适配阶段确认，不影响其他模块开发。

## 前端改成什么样

| 页面/区域 | 改动及展示要求 |
| --- | --- |
| 出水浊度预测 | 保留列表与详情入口；原水/投药输入来自平台，可手动演示；移除当前出水输入、分位数和达标概率；显示采样/目标/生成时间、预测值和异常原因 |
| 加药量推荐 | 合并Reverse和Search；显示最新工况、目标上下文、主结果kg/kt、参考泵流量dm³/min、实际泵流量、可查看浓度/流量、候选曲线；无依据时突出提示 |
| 多模态预测 | 图片预览、实际采集时间、水质匹配时间、偏差、目标时间、剩余提前量；显示图片质量/特征，不额外要求调用独立图像页 |
| 看板 | 单水质预测与多模态分开标注来源；同目标时刻才作直接对照；过期结果标历史，不当实时预警 |
| 数据中心与清洗 | 平台数据范围/图片清单→清洗任务→质量报告/数据集版本；原始数据只保留，不覆盖 |
| 模型训练 | 任务、时间范围、预设→后台进度及日志→候选评估→人工启用确认；将“训练完成可以使用/重载”改为“候选已生成，尚未启用” |
| 模型版本 | 显示各任务当前版本、候选、启用时间、历史版本回退；沿用现有访问机制，无新增权限角色 |
| 报警与人工处理 | 高浊度红色、可能可降药绿色，阈值/连续次数可配置；姓名、是否实际调药、实际剂量/执行时间同表单；关闭报警不等于执行推荐 |
| 周期详情和日志 | 分页及时间/状态搜索；关联水质、图片、版本、预测、实际出水与人工动作；缺失、恢复、迟到、失败和重试可追溯 |

真实泵流量与推荐参考流量视觉上分区。预测失败、数据未知不能显示0或正常绿灯。单位与标签修改须同步请求转换，不能只改文案。

## 时间匹配与抽帧接入

原始水质、出水和图片均保存实际采集时间与接收时间。预测输入t，标签t+48；图片τ对应水质基准τ−24、出水τ+24。原始数据不预先平移后再重复平移。

视频文件名起始时间加实际解码帧偏移得到图片时间；忽略已确认不可靠的画面水印。不额外叠加水印。水质近邻匹配容差≤60秒，保存真实匹配偏差，等距/冲突不任意选择。

每个小时视频尾部最近的质量合格图片做一次最新预测；其余帧登记保存、供训练。例10:59:58图片匹配10:35:58水质，目标11:23:58。迟于目标才完成的结果只归档；旧视频补传不能覆盖新结果。按视频/任务去重，不能每次轮询都重复报警。

当前Win7客户端只需video_dir、server_url；Win10接收端save_dir持久配置。现有接收协议为独立8765服务的`POST /api/v1/frames/{upload_id}`，JPEG请求体+时间元数据和摘要头，不是当前8000算法服务的一部分。

优先保留接收服务，由平台适配登记已完整保存的图片。若改为Java直接接收，必须实现相同请求头、摘要、幂等及响应语义，再变更客户端地址。现客户端仅支持HTTP主机/端口，不支持路径前缀；新增接口不能只修改URL就宣称适配完成。

平台先按时间找到图片，再用稳定图片ID定位可读文件，编号不是人工必填项。当前多模态仅上传file且图片时间由sample_time推算，待补真实image_time、引用读取及核验。接收端20MB与算法上传10MB限制需统一，不擅自压缩覆盖原图。详细协议见[抽帧接入说明](frame-integration.md)。

## 数据存储和历史处理

旧原始记录、预测、推荐、训练及模型记录均保留，标明一期来源。二期记录带新版本及时间口径，不能把旧预测当实测标签。平台现有integrated_data可继续用于历史查询，但新结果是否新增关联表由平台同事结合数据库结构实施，本文不预设破坏性迁移。

新预测至少保存任务/请求ID、输入快照、采样时间、图片ID和实际时间、目标时间、模型及预处理版本、生成时间、业务状态、结果与原因。结果成功但平台保存失败要重试留存，不重新生成同一轮业务副作用。

实际投药时间s与原报警周期分别保存，效果按s+48关联。没有实际执行记录就标未知；不自动等同推荐量。清洗训练使用可复现的平台数据快照，不依赖不断变化的最新查询。

### 旧数据生成风险

`IntegratedDataQueryServiceImpl.recalculatePredictAndPac`当前只返回零处理数，不是可用的自动回写链路。

`manualAdjustForApr8To10`代码实际针对2026-04-12至04-20区间：用实测浊度乘随机比例生成预测，实测泵量乘随机比例生成推荐，并写入数据库；另一方法随机改写温度。对应入口是`/integratedData/manual-adjust/apr8-10`和`/manual-adjust/temp-apr8-10`。方法名日期与实际代码范围不一致。

这只能证明代码有该能力，不能证明曾执行。二期下线这些旧功能、不调用、不删除既有数据；平台同事核查部署版本、调用记录与原始来源。无法确认来源的旧结果不用于模型能力或节药证明，可疑温度样本不直接进入可信训练集。保留、标记与训练筛选是不同操作。

## 四方实施顺序与验收

1. 冻结对接契约：确认字段单位、状态、Result包装、任务状态及图片元数据；旧运行公式与dose-indicator用途列为技术核查项。
2. Python补齐：去除辅助出水输入及说明，模型输入兼容检查；有效/无效推荐状态；多模态真实时间；后台清洗训练、版本及人工启用；平台存储适配和本地副作用隔离。
3. Java和前端联合适配：切换到二期调用；合并页面、清除概率分位展示；实现保存/分页/日志及单一调度；保留旧数据，取消旧功能入口。
4. 抽帧整合：接收、时间校验、登记、尾帧一次预测、其余归档；断网重试和断电恢复验收。
5. 上线：留可回退部署备份，停止一期业务调用与旧调度，二期成为正式运行主体；回退不覆盖或删除两期数据。

| 验收项 | 必须满足 |
| --- | --- |
| 基础预测 | 平台五项输入可调用，无当前出水要求；实际出水继续保存 |
| 剂量与单位 | 用已知泵流量/浓度/流量核对双向换算，前后端不重复转换 |
| 推荐异常 | 无可行候选/剂量不敏感/缺数据不显示正常边界建议 |
| 页面 | 不再显示分位数或达标概率，推荐页面合并；失败不展示0 |
| 时间 | 跨日、时区、60秒边界、冲突、迟到、尾帧回退有测试 |
| 调度与保存 | 重试/补传/重启不重复预测报警；看板可追溯到真实任务，非随机填值 |
| 人工动作 | 关闭报警与实际调药分开，实际执行时刻匹配正确结果 |
| 训练发布 | 后台可查询，不阻塞预测；训练完成不自动启用；可人工切换和回退 |
| 数据保护 | 迁移前后旧记录保留；模拟/手工调整与真实数据不混作训练标签 |
| 离线部署 | Win7/Win10实机抽帧、上传、模型计算、启动恢复及离线Swagger可用 |

## 尚待技术核实而非新增业务选择

| 未闭合项 | 取得证据的方法 | 对实施的影响 |
| --- | --- | --- |
| 旧公式实际值与PAC口径 | 已定位sys_config存储和SysConfigController；联调核对waterQualityModel.formulas及一组请求/响应/测量值 | 小数格式保留；只检查是否另有业务表达式，不再以配置缺文件阻塞方案 |
| 在线温度补表 | 平台提供真实温度表字段、日期/时间及记录可用时间 | 复用二期补表原则；区分实时可用与事后补录，不拿随机温度替代 |
| dose-indicator用途及返回 | 查调用方或在测试环境提供一次样例 | 决定合并到换算还是推荐；不得擅自删除未知业务 |
| 自动预测和写入的正式入口 | 部署任务配置、调用日志、integrated_data写入来源 | 确定停用哪个旧任务和新任务部署点 |
| 手工调整是否执行过 | 接口日志、数据库变更与原始源数据对照 | 仅影响历史数据可信范围，不授权清库 |
| 现场依赖及目录 | 部署时填写路径、地址，验证Win7/Win10运行 | 不要求此时增加现场配置问卷 |

这些项未核清前不宣称系统已可全量切换。既有[当前API说明](current-api.md)和[OpenAPI快照](openapi-current.json)只描述现状，不是本方案所有待补接口已实现的证明。
