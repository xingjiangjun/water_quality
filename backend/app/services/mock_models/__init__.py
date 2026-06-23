"""规则辅助函数集（沿用 CLAUDE.md 规定的 mock_models 模块名）。

历史上本模块存放纯 mock 预测模型；项目接入真实训练模型后，预测一律由
`app.ml.active_model` 中各任务激活的模型提供（未激活时接口返回 400，不再 mock 兜底）。

当前生产路径只复用本模块里**基于阈值的规则函数**，而非其中的 mock 预测：
- `turbidity_model._risk_level` / `._input_warnings`：风险等级判定与输入越界告警；
- `dosage_optimizer.recommend_dosage`：以激活的出水浊度模型为正向模型，扫描候选剂量。

各文件中仍保留的 `predict_*` mock 函数仅作离线参考/回归对照，不参与线上预测。
"""
