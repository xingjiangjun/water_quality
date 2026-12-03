# 联调交付自测记录

## 已完成

验证环境：Linux，Python 3.12.3，Node.js v22.22.2。实际直接依赖版本、包内文件摘要及模型清单以 MANIFEST.json 为准。

- 33项测试通过：交付白名单/模型依赖闭包、OpenAPI一致性、抽帧上传与去重、摘要校验、离线导入、实际帧时间、时滞对齐及低磁盘保护。
- demo前端 `npm run build` 通过。现有大chunk和第三方注释警告不影响构建，本轮未调整页面或拆分资源。
- `check_delivery.py` 在临时存储中实际调用健康、模型状态、OpenAPI、出水预测、加药推荐、图像评估、多模态接口，HTTP均为200；图像与多模态成功分支使用真实模型。
- 逐个加载并计算模型结果；打包器校验4个任务及关联辅助模型齐全。没有训练或切换在用模型。
- 抽帧完整包重新构建并CRC校验；主交付构建器会核对其中源码与当前源码一致，并将客户端默认服务器地址替换为127.0.0.1，部署时必须填写实际照片服务器地址。

测试命令（backend工作目录）：

```bash
.venv/bin/python -m pytest app/tests/test_handoff_package.py app/tests/test_integration_contract.py app/tests/test_floc_frame_sync.py app/tests/test_plant_frame_extractor.py app/tests/test_time_alignment.py -q
.venv/bin/python scripts/check_delivery.py
```

在解压包中也可运行相同命令。包内模型自测只针对所携带模型，不要求未发布的本机候选存在。

## 环境问题与边界

首次抽帧上传测试有5项因测试机磁盘剩余不足2GB而失败，保护行为符合设计。已将传输测试的磁盘容量改为测试替身，并新增低空间HTTP507且不保存图片的专项验证；现场程序阈值未改。本机实际空间不足的问题没有通过删除用户数据解决，不能在空间不足时宣称照片接收已可正常运行。

合成图片和人工输入只验证接口链路，不评价模型实际精度、节药能力或现场效果。未在Windows实机安装运行；未在全新网络环境下载依赖；未与Java整体平台联调；没有声称完成持续运行、开机自启或断网后端部署验收。

当前接口与未来设计的差异详见HANDOFF.md。测试通过不意味着同步训练已变成异步任务，也不意味着图片上传已自动接通平台调度。
