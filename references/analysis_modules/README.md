# 分析模块路由（先选模块，再加载内容）

> 目的：避免每次都全量检查「哪些模型能做、哪些不能做」。先用模块层做粗判断，不可用模块整块跳过；
> 选中的模块内才查模型门槛、才读模块文档、才写分析方案。

## 路由在流程中的位置

```
S1 数据体检 → R 模块路由（route_modules.py → modules.yaml）→ S2 字段绑定 → S3 口径 → S4 方案 → S5 编码 → S6 报告
```

- **硬规则**：未选中的模块不得打开对应文档、不查其下模型、不得使用其模型编号（`gate S4` 拦截）。
- **硬规则**：模块 `status: skipped`（如无 `drg_group` 字段时的 drg 模块）整块跳过，不逐模型试探。
- 选中的模块内，才按 `catalog.yaml` 的 `requires` 计算 `models_available`；`available: false` 的模型直接跳过并写入限制，不硬算。

## 预设模块

| 模块 id | 名称 | 回答什么问题 | 最低数据门槛（任一组合） | 文档 |
|---|---|---|---|---|
| `overview` | 基础描述 | 总量、分组计数、分布、覆盖、数据质量 | 无条件（兜底） | `overview.md` |
| `revenue` | 营收分析 | 收入/费用规模、结构、次均、项目、差异 | `money+dimension` 或 `money+time` | `revenue.md` |
| `drg` | DRG 运营分析 | 分组、CMI/权重、结余、病例结构、病组象限、标杆、组内差异 | `drg_group`（没有整块跳过） | `drg.md` |
| `efficiency` | 效率分析 | 床位使用、周转、住院日、时间/费用消耗、产能 | `bed` 或 `length_of_stay` 或 `drg_group+weight` | `efficiency.md` |
| `quality` | 质量与安全分析 | 死亡、并发症、感染、再入院等结局与质量 | `outcome_flag` | `quality.md` |
| `allocation` | 配置与绩效分析 | 市场份额、区域病源、项目核算、绩效诊断、四级穿透 | `external_region` 或 `item_detail` 或 `workload` | `allocation.md` |

能力识别、模型门槛、问题关键词全部在 `catalog.yaml`（机器可读，单一来源）。识别不到的派生能力
（如由入/出院日期推住院日）可用 `--assume length_of_stay`，并在报告中注明假设。

## 命令

```bash
# 1) 生成路由提案（只输出候选与跳过原因，不确认）
python <SKILL>/scripts/route_modules.py --dir <D> --question "<用户问题>"

# 2) 用户确认后写入选择（必须带 --confirm 原话；只能选 eligible 模块）
python <SKILL>/scripts/route_modules.py --dir <D> --question "<用户问题>" \
    --select revenue --confirm "<用户确认原话>"

# 3) 门禁
python <SKILL>/scripts/gate.py --dir <D> --stage route
```

输出 `modules.yaml` 要点：
- `capabilities`：从 profile.json 各表列名识别到的能力及证据列；
- `modules`：每个模块 `status`（`eligible_selected` / `eligible_unselected` / `skipped`）+ `reason` / `missing_sets`；
- `selected`：本次要做的模块（必须与 `plan.yaml.modules` 一致）；
- `models_available`：**只对 selected 模块**计算，每个模型 `available` + `missing`。

## 提问关键词与冲突处理

- 问题关键词命中多个模块 → 只推荐命中的 eligible 模块，由用户确认取舍（不默认全做）。
- 关键词无命中 → 推荐全部 eligible 模块并标 `needs_user_choice: true`，必须问用户。
- 用户指定了不可用模块（如无 DRG 字段却要求 DRG 分析）→ 脚本拒绝选择并打印缺失能力；先补数据，不得硬算。
- 模块选定后只读 `doc` 指向的模块文档 + 模型库中 `models_available: true` 的模型条目。
