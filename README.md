# 医数小卫士（med-data-guardian）

一个给数据分析场景用的 AI skill：**只带「判断力与规范」，不带「固定答案」**。
它把业务原理、口径规范、数据质量判定、分析模块/模型、报告红线内置到 skill；具体字段映射、口径卡、分析代码和报告在用户本地按**实际数据表**现场生成，并把每次经用户确认的事实沉淀到**独立于工具软件与会话的业务资产目录**，长期使用会越来越贴合本机构。

> **一句话定位：强规范、强代码、弱 AI 介入（受控 AI）。**
>
> - **强规范**：口径、红线、字段绑定、模块与模型门槛写成必须交的工件，而不是提示词里的一句“请参考规范”。
> - **强代码**：计算、校验、报告数字注入、复现锁都由本地确定性脚本完成；数字不交给 AI 口算。
> - **弱 AI 介入**：AI 主要负责理解问题、发现歧义、提出字段/模块/模型方案、在用户端编写/调整分析代码与解释结论；AI **不掌握计算真值、不自行拍板口径、不自由改写数字**。这不是“能力弱”，而是**权限小、介入少、受工件与门禁约束**。
>
> 带来的直接收益：输出稳定性更高（数字与规则路径可复核、可复现），同时也大幅降低了数据隐私暴露面（见下文“隐私与合规”）。

> 适用：医院运营/病案/医保/财务等提供 `xlsx` / `csv` / `parquet` 数据表，要求做数据体检、基础分析、算指标、出简单报告、核对数据或确认口径的场景。

## 它能解决什么

- **规范 AI 行为**：先看数据画像、再绑定字段、口径有歧义先问；不允许猜列名、把单月当趋势、把 0/空当真实值、口算改数、编造原文依据。
- **内置业务逻辑根基**：医院运营指标口径原则、双日期/院区/科室映射约定、DRG 结算与结余两套口径、19 个 DRG 运营分析模型（M-01～M-19）、HQMS 2020 接口字段预设（811 个代码→官方字段名）、常见误用与报告解读规范。
- **先模块路由，再加载模型**：先按数据能力选 `overview / revenue / drg / efficiency / quality / allocation` 模块；不可用模块整块跳过（例如没有 DRG 分组字段就不做 DRG 分析），选中模块内再按数据门槛判断模型可用性。
- **强门禁可检查**：每阶段产物有 schema，`gate.py` 校验不过不得继续；报告数字只能由 `render_report.py` 从 `outputs/refs.json` 注入；`verify_trace.py` / `verify_repro.py` 做逐格对账与复现锁；本地知识写入必须带用户确认原话。
- **独立业务资产**：本地口径/字段映射/坑与历次分析存放在用户指定的绝对路径 `<HOME>`，不放在 skill 安装目录、agent 会话目录或具体工具目录；换工具/重装 skill 不丢资产。

## 目录结构

```
med-data-guardian/
├── SKILL.md                     # 入口：触发描述、工作流、红线、按需读取路由
├── LICENSE                      # MIT
├── README.md
├── references/
│   ├── workflow/                # 工作流/数据质量/字段绑定/口径确认/因子分析/报告规范/沉淀协议
│   ├── guardrails/              # 红线十条、误用案例库
│   ├── analysis_modules/        # 6 个预设模块 + catalog.yaml（模块/模型数据门槛）
│   └── domain/                  # 领域包：指标口径原则、字段约定、DRG 指标与模型、
│                                # DRG运营分析模型库（19 个）、HQMS 接口字段预设、误用/解读规范
├── scripts/
│   ├── caliber_home.py          # 业务资产目录解析/指定/切换（独立于工具）
│   ├── inspect_tables.py        # 数据表盘点 + HQMS 标准名标注
│   ├── profile_columns.py       # 列画像（缺失/解析率/日期月份/离群等）
│   ├── route_modules.py         # 模块路由（先选模块，再算模型可用性）
│   ├── gate.py                  # S1→route→S2..S6 强门禁状态机
│   ├── verify_anchor.py         # 原文锚点/用户确认校验
│   ├── verify_provenance.py     # 字段映射与代码读取列一致性校验
│   ├── check_coverage.py        # 覆盖度（含来源/分区月）校验
│   ├── verify_delivery.py       # 异常五信号/漏斗/全 0 检查
│   ├── render_report.py         # 报告数字注入渲染
│   ├── verify_trace.py          # 报告 ↔ 产物逐格追溯
│   ├── verify_repro.py          # 复现锁
│   ├── verify_xlsx_semantics.py # XLSX 合法性与非法公式检查
│   └── caliber_write.py         # 本地知识确认写入（必须 --confirm）
├── templates/                   # quality/field_map/caliber/plan/report/沉淀提案 模板
└── tests/run_gate_tests.py      # 门禁正/负向自测（31 项）
```

## 安装

### 1. 依赖

- Python 3.9+
- `pandas`、`PyYAML`、`openpyxl`（读 xlsx）
- `pyarrow`（读 parquet；读 `.xls` 另需 `xlrd`）

```bash
pip install pandas PyYAML openpyxl pyarrow
```

脚本本身只用上述依赖与标准库，不联网、不做遥测。

### 2. 解压安装

- CodeBuddy：将发布包解压到 `~/.codebuddy/skills/`（Windows 为 `%USERPROFILE%\.codebuddy\skills\`），得到 `med-data-guardian/` 目录（含 `SKILL.md`）。
- 其他支持 `SKILL.md` 的 agent 工具：放入其 skills 目录即可；**业务资产不随工具走**（见下）。
- skill 目录视为**只读安装包**，升级/重装直接替换该目录；不要在 skill 目录里写业务数据。

安装后自检：

```bash
python <SKILL>/tests/run_gate_tests.py        # 期望 SUMMARY: total=31 pass=31 fail=0
```

## 首次使用

### 1. 指定独立业务资产目录（首次必须）

```bash
# 未配置时退出 2，提示需要用户指定路径
python <SKILL>/scripts/caliber_home.py --ensure

# 用户指定任意绝对路径（独立于工具/会话），初始化骨架并持久化
python <SKILL>/scripts/caliber_home.py --home "D:\运营分析\口径资产"
python <SKILL>/scripts/caliber_home.py --ensure

# 以后随时可切换/迁移资产路径（旧目录可整体复制过去）
python <SKILL>/scripts/caliber_home.py --home "E:\新的资产目录"
```

解析优先级：`--home` > 环境变量 `CALIBER_HOME` > 用户级配置
（Windows `%APPDATA%\med-data-guardian\config.json`；macOS `~/Library/Application Support/med-data-guardian/config.json`；Linux `~/.config/med-data-guardian/config.json`，可用 `CALIBER_CONFIG_DIR` 覆盖）。

`<HOME>` 下的结构：`profile.yaml`、`glossary/`、`field_maps/`、`gotchas/`、`decisions.jsonl`、`_history/`、`analyses/<日期>-<任务>/`。

### 2. 执行一次分析

在分析目录 `<HOME>/analyses/<YYYYMMDD>-<slug>/`（下称 `<D>`）中按工作流执行：

```bash
# S1 数据体检
python <SKILL>/scripts/inspect_tables.py <输入文件或目录...> --out <D>/profile.json
python <SKILL>/scripts/profile_columns.py --profile <D>/profile.json
#   写 quality.yaml 后校验
python <SKILL>/scripts/gate.py --dir <D> --stage S1

# route 模块路由：先看候选/跳过原因；用户确认后 --select + --confirm
python <SKILL>/scripts/route_modules.py --dir <D> --question "<用户问题>"
python <SKILL>/scripts/route_modules.py --dir <D> --question "<用户问题>" \
    --select revenue --confirm "<用户确认原话>"
python <SKILL>/scripts/gate.py --dir <D> --stage route

# S2 字段绑定 → S3 口径卡 → S4 分析方案（写对应 yaml 后逐阶段 gate）
# S5 编写并运行 <D>/code/*.py 产出 outputs/ 与 funnel.json → gate --stage S5
# S6 写 report.yaml → 渲染 → 记录复现 → final gate
python <SKILL>/scripts/render_report.py --dir <D>
python <SKILL>/scripts/verify_repro.py --dir <D> --record
python <SKILL>/scripts/gate.py --dir <D> --stage final
```

**交付标准**：贴出 `GATE: FINAL status=PASS` 与产物路径；未 PASS 不出数、不写报告。
门禁退出码：`0` PASS｜`2` 工件缺失/口径未确认/锚点不实/覆盖不足/模块未确认｜`3` 已计算但校验未过。

### 3. HQMS 病案首页（全国统一接口）

- 内置《HQMS 接口规范（2020）》811 个代码→字段名映射（`references/domain/hqms_fields_2020.yaml`）。
- `inspect_tables.py` 会给命中列自动加 `standard_name`（如 `D01`→`住院总费用`、`B15`→`出院时间`、`B16C`→`出院科别`、`A48`→`病案号`、`B20`→`实际住院（天）`）。
- `route_modules.py` 自动用标准名识别数据能力，无需再 `--assume`；未收录的本地扩展代码（如 `C17x01C`）仍须询问，不得猜。
- 预设只解决字段名：科室代码翻译、值域映射、跨期结算归月、指标口径仍需按口径确认。

## 领域模块与模型

| 模块 | 用途 | 最低数据门槛（任一组合） |
|---|---|---|
| `overview` | 基础总量/分布/覆盖/数据质量 | 无条件 |
| `revenue` | 营收规模、结构、次均、项目/科室差异 | `money+dimension` 或 `money+time` |
| `drg` | 分组覆盖、CMI、权重、结余、病例结构、病组象限、标杆、组内差异 | `drg_group`（无则整块跳过） |
| `efficiency` | 床位/周转/住院日/消耗指数/产能 | `bed` 或 `length_of_stay` 或 `drg_group+weight` |
| `quality` | 死亡、并发症、感染、再入院等结局与质量 | `outcome_flag` |
| `allocation` | 市场/学科/项目核算/绩效/四级穿透 | `external_region` 或 `item_detail` 或 `workload` |

- 19 个 DRG 运营分析模型（M-01～M-19）在 `references/domain/DRG运营分析模型库.md`；
- 只有选中模块内且 `models_available: true` 的模型可进入方案；`plan.models_used` 引用未选模块或门槛不满足的模型会被 `gate S4` 拦截；
- 模型是分析尺子，不是官方口径或判决：参考结余一律带「参考」，不拿单例盈亏考核个人，低例数（默认 <30）不上图/不排名。

## 沉淀与确认

分析结束后按 `templates/沉淀提案.md` 给用户逐条确认，确认后用 `caliber_write.py` 写入（省略 `--caliber-root` 时自动写 `<HOME>`）：

```bash
python <SKILL>/scripts/caliber_write.py --type glossary --id G-001 \
    --content-file <卡片.md> --confirm "<用户确认原话>"
```

- 缺 `--confirm` 直接退出 2；update 自动归档旧版本到 `_history/` 并写 `decisions.jsonl`。
- 只沉淀约定与事实（口径、字段映射、坑、偏好），**不存原始数据、患者明细或大产物**。

## 隐私与合规

**结构性隐私优势（为什么通常不必过度担心）：**

- **本地计算**：数据读取、过滤、聚合、校验、报告渲染全部在本机脚本中完成；脚本不发起网络请求、不采集遥测、不连接外部数据库、不上传数据。
- **AI 不接触全量原始数据**：正常情况下 AI 主要看数据画像（列名/类型/缺失/分布摘要/月份覆盖）和聚合结果，生成的代码在本地运行、结果落本地文件；不需要把整张明细表贴进对话。
- **AI 不掌握计算与结论真值**：数字只能由脚本写入 `outputs/` 并经 `render_report.py` 注入报告；门禁、逐格对账与复现锁限制 AI 自由发挥——这既提高稳定性，也减少了敏感数据在模型上下文里被反复转述/改写的机会。
- **资产本地化**：口径/字段映射/坑/历次分析存放在用户指定的独立目录 `<HOME>`（可按机构要求放内网目录或加密盘），不随工具会话外流。

**仍需注意的边界（不等于零风险）：**

- 模型/agent 平台仍可能接收到本次会话中被读取的内容（例如 `profile.json` 中的少量样本、统计摘要、生成的报告文字）；**不要把含姓名、证件号、联系方式等敏感个人信息当作普通列直接投喂**，建议先用脱敏视图/剔除敏感列，或仅在受控环境使用。
- `inspect_tables.py` 当前会在 `profile.json` 中保留前 3 行样本（用于字段识别证据）；若数据含可识别个人信息，请先脱敏或用不含敏感列的输入表。
- 输出产物（CSV/报告）可能包含聚合结果或小样本计数，对外分享前请按机构数据安全规范审查；`decisions.jsonl` / 分析目录请纳入访问控制。
- 合规责任仍在使用者：请遵守所在机构与当地法规对患者隐私、数据出境与 AI 使用的要求。
- **免责声明**：内置内容为分析方法论与通用规范整理，**不是官方口径、结算依据或医疗/法律意见**；DRG 版本、权重、费率、支付标准、阈值等属地参数必须由用户提供并按当地现行文件确认；对外发布结果前请复核原始数据与口径。

## 已知限制

1. **能力识别依赖列名**（中文名或 HQMS 2020 标准名）；非 HQMS 的代码列、特殊表头或无中文名的列需用户提供字段字典，或通过 `--assume` 显式声明派生能力并留假设记录。
2. **单次分析指标阈值**：`plan.metrics` ≤ 5（小粒度交付；超出会被 S4 拦截）。
3. **覆盖度识别**：需要表中存在“全表行都落在同一月份”的日期列（如 `结算日期`/`month`）作为来源/分区月；若没有，只能退回按日期列出现月份判断，跨期结算数据的敏感度会下降。
4. **脚本不等同隔离沙箱**：生成的 Python 代码以用户权限运行，请只对自己信任的数据与环境使用；门禁是流程约束，不是安全沙箱。
5. **口径出数责任**：skill 会先问/标注歧义，但最终口径取舍由用户确认；用户确认错误或数据源本身缺失时，skill 不能保证结论正确。
6. **锚点校验**：原文锚点仅验证引文是内置参考文件/用户提供文本的真实子串，不等于政治/医疗/政策效力审核。

## 测试

```bash
python tests/run_gate_tests.py
```

覆盖：完整正向分析链路 S1→S6、口径 pending、编造锚点、低置信度字段、覆盖度/单月趋势、来源/分区月缺失、未登记列、全 0 输出、报告篡改、缺失 ref、质量阻断未确认、模型越权引用、模块路由跳过/拒绝、HQMS 预设识别、资产目录首次指定/切换/复用/环境变量覆盖、确认写入锁等（31 项）。

## 许可

MIT License，见 [LICENSE](LICENSE)。
