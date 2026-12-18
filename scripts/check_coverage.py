#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""覆盖度断言（防 B 类：单月/单份读取当完整数据；区分来源分区月与业务日期跨期）。

背景（重要）：
  - 明细表常按「结算月 / 来源月」切分；一笔费用可能在之后月份结算，因此 `出院日期` 等业务日期
    会跨到更早月份出现。这是正常跨期结算，不是脏数据。
  - 但「业务日期列里出现过某个月」不等于该月被完整覆盖：只有结算月 8/9 月的文件时出现 7 月
    出院日期，只包含「7 月出院且在 8/9 月结算」的部分病例，不能据此做 7–9 月趋势。

检查：
  1. 每表非空、无读取错误。
  2. 识别每表的「来源/分区月」：某日期列在该表全部行上都落在同一个月
     （months 只有一个键，且该键计数 = 表行数）。
  3. 对每个 metric 的 scope.date_field：
     - 请求区间 `start..end` 的每个月必须出现在 date_field 中（date_field 自身完整性）；
     - 若该表识别出来源/分区月：请求区间每个月还必须在来源/分区月集合中
       （缺月 → FAIL；历史业务日期里零星出现某月不算该月完整覆盖）。
  4. trend/comparison/attribution 或 plan.comparisons：
     所选指标所属表若都有来源/分区月，则这些来源/分区月必须 ≥2 个；否则退回看日期列月份数 ≥2。

用法: python check_coverage.py --dir <analysis_dir>
输出: COVERAGE: tables=n ... / WARN / ISSUE / RESULT
退出码: 0=PASS, 2=FAIL
"""
import argparse
import json
import os
import sys

import yaml

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass


def load_yaml(path):
    if not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8') as f:
        return yaml.safe_load(f)


def month_list(start, end):
    try:
        ys, ms = map(int, str(start)[:7].split('-'))
        ye, me = map(int, str(end)[:7].split('-'))
    except Exception:
        return None
    out = []
    y, m = ys, ms
    while (y, m) <= (ye, me) and len(out) < 600:
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            m, y = 1, y + 1
    return out


def find_col_profile(profile, table_id, column):
    for t in profile.get('tables', []):
        if t.get('id') == table_id:
            for c in t.get('columns', []):
                if c.get('name') == column:
                    return c.get('profile') or {}
    return None


def infer_partition_month(table):
    """推断表的来源/分区月。

    条件：某列在该表全部行上解析出同一个月份（months 单键且计数 == n_rows）。
    返回 (set_of_months | None, detail)。
    detail 正常时为列名列表；冲突时为 ['conflict:...'] 描述。
    """
    n = int(table.get('n_rows') or 0)
    if n <= 0:
        return None, []
    by_month = {}
    cand = []
    for c in table.get('columns') or []:
        pr = c.get('profile') or {}
        months = pr.get('months') or {}
        if len(months) == 1:
            k, v = next(iter(months.items()))
            if v == n:
                by_month.setdefault(k, []).append(c.get('name'))
                cand.append(c.get('name'))
    if not by_month:
        return None, []
    if len(by_month) > 1:
        desc = '; '.join(f"{k}<-{v}" for k, v in sorted(by_month.items()))
        return None, ['conflict:' + desc]
    return set(by_month.keys()), cand


def main():
    ap = argparse.ArgumentParser(description='校验数据覆盖度（含来源/分区月）')
    ap.add_argument('--dir', required=True)
    a = ap.parse_args()
    d = a.dir
    issues, warns = [], []
    with open(os.path.join(d, 'profile.json'), encoding='utf-8') as f:
        prof = json.load(f)
    tables = prof.get('tables', [])
    if not tables:
        issues.append('profile.json 没有任何表')
    for t in tables:
        if t.get('error'):
            issues.append(f"表 {t.get('id')} 读取失败: {t['error']}")
        if t.get('n_rows', 0) <= 0 or t.get('n_cols', 0) <= 0:
            issues.append(f"表 {t.get('id')} 为空（rows={t.get('n_rows')} cols={t.get('n_cols')}）")

    # 逐表识别来源/分区月
    partition = {}  # table_id -> sorted list of months
    for t in tables:
        tid = t.get('id')
        pm, detail = infer_partition_month(t)
        if pm:
            partition[tid] = sorted(pm)
        elif detail and str(detail[0]).startswith('conflict:'):
            warns.append(f"表 {tid} 分区月候选冲突，未采用分区月判定: {detail[0]}")

    cal = load_yaml(os.path.join(d, 'caliber.yaml')) or {}
    plan = load_yaml(os.path.join(d, 'plan.yaml')) or {}
    atype = str(plan.get('analysis_type') or '').lower()
    need_multi = atype in ('trend', 'comparison', 'attribution') or bool(plan.get('comparisons'))

    seen_months = []
    metric_tables = []
    for m in cal.get('metrics') or []:
        mid = m.get('id', '?')
        scope = m.get('scope') or {}
        df_ref = scope.get('date_field')
        colprof = None
        target_table = None
        if isinstance(df_ref, dict):
            target_table = df_ref.get('table')
            colprof = find_col_profile(prof, target_table, df_ref.get('column'))
            if colprof is None:
                issues.append(f"[{mid}] scope.date_field {df_ref} 在 profile.json 中找不到")
                continue
        elif isinstance(df_ref, str) and df_ref:
            # 通过 field_map 概念找字段
            fm = load_yaml(os.path.join(d, 'field_map.yaml')) or {}
            hit = [f for f in fm.get('fields') or [] if f.get('concept') == df_ref]
            if not hit:
                issues.append(f"[{mid}] scope.date_field 概念未登记: {df_ref}")
                continue
            target_table = hit[0].get('table')
            colprof = find_col_profile(prof, target_table, hit[0].get('column'))
            if colprof is None:
                issues.append(f"[{mid}] scope.date_field 无法画像: {df_ref}")
                continue
        if colprof is None:
            issues.append(f"[{mid}] 未声明 scope.date_field，无法验证月份覆盖")
            continue
        if target_table:
            metric_tables.append(target_table)
        if not colprof.get('months'):
            issues.append(f"[{mid}] 日期列无可解析月份（date_parse_rate={colprof.get('date_parse_rate')}）")
            continue
        obs = sorted(colprof['months'].keys())
        seen_months += obs
        if 'total' in (str(m.get('name', '')) + str(scope.get('filters', ''))).lower():
            warns.append(f"[{mid}] 指标含“total/合计”字样，请确认是否误用合计行")
        start, end = scope.get('start'), scope.get('end')
        if start and end:
            want = month_list(start, end)
            if want:
                missing = [x for x in want if x not in colprof['months']]
                if missing:
                    df_col = df_ref.get('column') if isinstance(df_ref, dict) else (
                        (df_ref if isinstance(df_ref, str) else '?'))
                    issues.append(f"[{mid}] 范围内缺月份: {missing}（{target_table}.{df_col} 实际 {obs}）")
                # 关键：来源/分区月才是文件覆盖判据；历史业务日期里零星出现某月不算完整覆盖
                if target_table in partition:
                    pms = partition[target_table]
                    miss_pm = [x for x in want if x not in pms]
                    if miss_pm:
                        issues.append(
                            f"[{mid}] 来源/分区月未覆盖请求月份: {miss_pm}"
                            f"（表 {target_table} 分区月={pms}；date_field 中零星历史月份不代表完整覆盖）")

    if need_multi:
        if metric_tables and all(t in partition for t in metric_tables):
            avail = sorted(set().union(*[set(partition[t]) for t in metric_tables]))
            if len(avail) < 2:
                issues.append(
                    f"分析类型={atype or 'comparison'} 需要 ≥2 个月，但输入表来源/分区月仅覆盖 {avail}"
                    f"（业务日期里的历史月份不算完整覆盖）")
        elif len(set(seen_months)) < 2:
            issues.append(f"分析类型={atype or 'comparison'} 需要 ≥2 个月，但数据仅覆盖 {sorted(set(seen_months))}")

    pm_print = sorted(set().union(*[set(v) for v in partition.values()])) if partition else []
    print(f"COVERAGE: tables={len(tables)} months={len(set(seen_months))} "
          f"partition_months={len(pm_print)} "
          f"range={min(seen_months) if seen_months else '-'}~{max(seen_months) if seen_months else '-'}")
    if partition:
        print('COVERAGE: 来源/分区月=' + ','.join(pm_print))
    for w in warns:
        print(f"WARN: {w}")
    for x in issues:
        print(f"ISSUE: {x}")
    print('RESULT: ' + ('FAIL' if issues else 'PASS'))
    return 2 if issues else 0


if __name__ == '__main__':
    sys.exit(main())
