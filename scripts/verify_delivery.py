#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交付前异常信号检查（防 E 类：脚本没报错当完成）。

对 outputs/ 内产物 + funnel.json 做独立读取与判定：
  - 输出是否存在、可读、非空（0 行/0 列 FAIL）
  - 数值列是否全为 0（全部数值列皆 0 → FAIL；单个数值列全 0 → WARN）
  - 若存在月份列：计划需多月（trend/comparison/attribution）却只有 1 个月 → FAIL
  - 环比突变（末两期比值 ≥5 倍或 ≤0.2）→ WARN
  - 漏斗 funnel.json 必须存在、末步行数 >0；筛后行数增加 → WARN

用法: python verify_delivery.py --dir <analysis_dir>
输出: DELIVERY: files=n rows=... / WARN / ISSUE / RESULT
退出码: 0=PASS, 3=FAIL
"""
import argparse
import json
import os
import sys

import pandas as pd
import yaml

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

DATA_EXT = ('.csv', '.xlsx', '.json')
MONTH_COLS = ('month', '月份', '年月', 'period', '统计月份', '结算月份', '月份标签')


def load_yaml(path):
    if not os.path.isfile(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return yaml.safe_load(f) or {}


def read_csv_any(fp):
    for enc in ('utf-8-sig', 'utf-8', 'gb18030'):
        try:
            return pd.read_csv(fp, encoding=enc)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(fp)


def read_output(fp):
    ext = os.path.splitext(fp)[1].lower()
    if ext == '.csv':
        return [('', read_csv_any(fp))]
    if ext == '.xlsx':
        return list(pd.read_excel(fp, sheet_name=None).items())
    if ext == '.json':
        with open(fp, encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, list):
            return [('', pd.DataFrame(data))]
        if isinstance(data, dict):
            if data and all(isinstance(v, dict) for v in data.values()):
                # dict-of-dict：可能是 refs.json 之类，跳过
                return []
            return [('', pd.DataFrame([data]))]
    return []


def numeric_cols(df):
    out = {}
    for c in df.columns:
        s = df[c]
        if pd.api.types.is_numeric_dtype(s):
            num = pd.to_numeric(s, errors='coerce')
        else:
            nn = s.dropna()
            if len(nn) == 0:
                continue
            cand = pd.to_numeric(nn, errors='coerce')
            if cand.notna().mean() < 0.9:
                continue
            num = pd.to_numeric(s, errors='coerce')
        if num.notna().any():
            out[c] = num
    return out


def main():
    ap = argparse.ArgumentParser(description='交付前异常信号检查')
    ap.add_argument('--dir', required=True)
    a = ap.parse_args()
    d = a.dir
    issues, warns = [], []
    outdir = os.path.join(d, 'outputs')
    if not os.path.isdir(outdir):
        print('DELIVERY: FAIL outputs/ 不存在')
        return 3
    files = sorted(f for f in os.listdir(outdir)
                   if not f.startswith('.') and os.path.splitext(f)[1].lower() in DATA_EXT)
    data_files = [f for f in files if f != 'refs.json']
    if not data_files:
        issues.append('outputs/ 没有数据产物（csv/xlsx/json，refs.json 不算）')

    plan = load_yaml(os.path.join(d, 'plan.yaml'))
    atype = str(plan.get('analysis_type') or '').lower()
    need_multi = atype in ('trend', 'comparison', 'attribution') or bool(plan.get('comparisons'))

    n_tables = 0
    for fn in data_files:
        fp = os.path.join(outdir, fn)
        if os.path.getsize(fp) == 0:
            issues.append(f'{fn}: 文件为空(0 字节)')
            continue
        try:
            tables = read_output(fp)
        except Exception as e:
            issues.append(f'{fn}: 读取失败 {e}')
            continue
        if not tables:
            warns.append(f'{fn}: 非表格数据（已跳过信号检查）')
            continue
        for sheet, df in tables:
            n_tables += 1
            tag = f'{fn}[{sheet}]' if sheet else fn
            if df is None or len(df) == 0 or len(df.columns) == 0:
                issues.append(f'{tag}: 空表 rows={0 if df is None else len(df)}')
                continue
            nums = numeric_cols(df)
            if nums:
                zero_cols = [c for c, s in nums.items() if s.dropna().abs().sum() == 0]
                if len(zero_cols) == len(nums):
                    issues.append(f'{tag}: 所有数值列全为 0 → {zero_cols}')
                elif zero_cols:
                    warns.append(f'{tag}: 数值列全为 0 → {zero_cols}')
            # 月份列检查
            mcol = next((c for c in df.columns if str(c).strip().lower() in
                         [x.lower() for x in MONTH_COLS]), None)
            if mcol is not None:
                months = sorted({str(x).strip() for x in df[mcol].dropna().unique()})
                if len(months) == 1:
                    msg = f'{tag}: 月份列 {mcol} 只有 1 个月({months[0]})'
                    if need_multi:
                        issues.append(msg + '，但计划要求趋势/对比/归因')
                    else:
                        warns.append(msg)
                # 环比突变提示
                if len(months) >= 2 and nums:
                    for c, s in nums.items():
                        try:
                            g = pd.DataFrame({'m': df[mcol].astype(str), 'v': s}).groupby('m')['v'].sum().sort_index()
                            v1, v2 = g.iloc[-2], g.iloc[-1]
                            if v1 != 0 and abs(v2 / v1) >= 5 or (v1 != 0 and abs(v2 / v1) <= 0.2):
                                warns.append(f'{tag}: {c} 末两期突变 {g.index[-2]}={v1:.4g} → {g.index[-1]}={v2:.4g}')
                        except Exception:
                            pass

    # 漏斗
    funnel_path = os.path.join(d, 'funnel.json')
    if not os.path.isfile(funnel_path):
        issues.append('缺少 funnel.json（每步筛选前/后行数）')
    else:
        try:
            with open(funnel_path, encoding='utf-8') as f:
                fj = json.load(f)
            steps = fj.get('steps') if isinstance(fj, dict) else fj
            if not isinstance(steps, list) or not steps:
                issues.append('funnel.json 没有 steps')
            else:
                prev = None
                for i, st in enumerate(steps):
                    rows = st.get('rows') if isinstance(st, dict) else None
                    if not isinstance(rows, int):
                        issues.append(f'funnel.json steps[{i}] 缺少整数 rows')
                        continue
                    if rows < 0:
                        issues.append(f'funnel.json steps[{i}] rows<0')
                    if prev is not None and rows > prev:
                        warns.append(f"funnel.json 第 {i} 步行数增加 {prev} → {rows}（确认是 join 还是口径错）")
                    prev = rows
                last = steps[-1].get('rows') if isinstance(steps[-1], dict) else None
                if last == 0:
                    issues.append('funnel.json 末步行数为 0（筛选后无数据，不得出数）')
        except Exception as e:
            issues.append(f'funnel.json 解析失败: {e}')

    print(f'DELIVERY: files={len(files)} tables={n_tables}')
    for w in warns:
        print(f'WARN: {w}')
    for x in issues:
        print(f'ISSUE: {x}')
    print('RESULT: ' + ('FAIL' if issues else 'PASS'))
    return 3 if issues else 0


if __name__ == '__main__':
    sys.exit(main())
