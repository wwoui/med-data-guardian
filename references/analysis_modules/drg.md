# 模块：DRG 运营分析（drg）

- **入口硬门槛**：数据里必须有 DRG 分组信息（`drg_group`：DRG 组/代码/名称、细分组、ADRG、病组）。
  **没有则整块 skipped**，不检查其下任何模型、不引用任何 M 模型编号。
- **可用模型**：先看 `models_available`（由 `route_modules.py` 对选中的 drg 模块计算），只加载 `available: true` 的模型说明，
  其余在计划限制里写「缺字段，未做」。禁止逐个模型试探凑数。

## 模型与最低字段

| 模型 | 最低字段（capabilities） | 说明 |
|---|---|---|
| M-10 病例类型六分法 | drg_group + case_type + money + payment_standard | 先分层；极高/极低 vs 正常组占比分母不同，不可相加 |
| M-11 权重分段结余 | drg_group + weight + money + payment_standard | 必须同时给结余率或费用消耗指数，防基数效应 |
| M-01 权重-结余四象限 | weight + payment_standard + money | 正常组做象限；低例数(<30)不上图；与 M-02 费用维度共线 |
| M-18 标杆病例 | drg_group + money + payment_standard + cost_structure | 阈值 80%–105% 等院内参数须用户确认；四项影响率非构成比 |
| M-19 组内诊断差异 | drg_group + diagnosis + money（surgery 建议） | 4位组内权重是常量；p 值+效应量并报；FDR 校正 |
| M-02 双指数 | money + payment_standard + length_of_stay | 缺标准住院日→只做费用指数并标注 |
| M-14 费用结构拆解 | money + cost_structure | 需分类费用明细 |
| M-13 项目频度分层 | drg_group + item_detail | 需病例-项目使用明细，聚合费用不能做 |
| M-04 CMI-用药强度 | weight + drug_intensity | 无用药强度不用费用占比冒充 |
| M-12 集中度 | money | 定重点病组/清单 |
| M-15 四级穿透 / M-16 / M-17 | money+dimension / 框架 | 穿透不得个人排名；框架不替代分析 |

## 推荐链路

- 病组/科室整体：M-10 结构 → M-11 结余来源 → M-01 定动作；
- 亏损定位：CV/变异 → M-19 组内差异 → M-18 费用项 → M-14 量价拆解；
- 没有 weight/payment_standard 时：只做分组描述/集中度，不硬算 CMI/结余/象限。

## 口径红线

先定病例范围（DRG结算病例/入组病例/正常组）、费用口径、权重与支付标准版本；属地参数由用户提供并标注；
参考结余带「参考」；权重/费率/倍率线/住院日阈值版本必须标；不拿单例盈亏考核个人；低例数不下结论。
