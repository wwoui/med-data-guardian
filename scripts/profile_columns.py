#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""列画像：给 profile.json 的每列补事实画像（不判业务口径）。

补充内容：非空率、唯一值、top5、数值/日期解析率、数值范围与离群数、
日期覆盖月份、前导零值数。供 check_coverage / verify_delivery / 口径确认使用。

用法:
  python profile_columns.py --profile <profile.json> [--out <profile.json>]
"""
import argparse
import json
import os
import re
import sys

import pandas as pd

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass


def read_table(path, sheet):
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.xlsx', '.xls'):
        return pd.read_excel(path, sheet_name=sheet) if sheet else pd.read_excel(path)
    if ext == '.csv':
        last = None
        for enc in ('utf-8-sig', 'utf-8', 'gb18030'):
            try:
                return pd.read_csv(path, encoding=enc)
            except UnicodeDecodeError as e:
                last = e
        raise last
    if ext == '.parquet':
        return pd.read_parquet(path)
    raise ValueError('unsupported ext: ' + ext)


def profile_col(s):
    n = len(s)
    nonnull = s.dropna()
    nn = len(nonnull)
    d = {
        'null_count': int(n - nn),
        'non_null_rate': round(nn / n, 4) if n else None,
        'n_unique': int(nonnull.nunique()),
    }
    vc = nonnull.astype(str).value_counts().head(5)
    d['top5'] = [{'value': str(k), 'count': int(v)} for k, v in vc.items()]

    is_str = nonnull.dtype == object or str(nonnull.dtype).startswith('string') or str(nonnull.dtype) == 'category'
    num = pd.to_numeric(nonnull, errors='coerce')
    num_rate = float(num.notna().mean()) if nn else 0.0
    d['numeric_parse_rate'] = round(num_rate, 4)
    if num_rate >= 0.9 and num.notna().any():
        d['numeric_min'] = float(num.min())
        d['numeric_max'] = float(num.max())
        q1, q3 = num.quantile([0.25, 0.75])
        iqr = q3 - q1
        if iqr > 0:
            low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            d['outlier_count'] = int(((num < low) | (num > high)).sum())
        else:
            d['outlier_count'] = 0
    else:
        d['numeric_min'] = None
        d['numeric_max'] = None
        d['outlier_count'] = None

    # 日期解析：仅对非纯数值列尝试，避免把普通数字当纳秒时间戳
    months = {}
    date_rate = 0.0
    dt = None
    if nn and not (num_rate >= 0.9 and not is_str):
        s_str = nonnull.astype(str)
        pure_num = s_str.str.fullmatch(r'-?\d+(\.\d+)?').mean()
        if pure_num < 0.95:
            dt = pd.to_datetime(s_str, errors='coerce')
            date_rate = float(dt.notna().mean())
    if date_rate >= 0.9 and dt is not None and dt.notna().any():
        d['date_min'] = str(dt.min())[:10]
        d['date_max'] = str(dt.max())[:10]
        ym = dt.dt.strftime('%Y-%m').value_counts().sort_index()
        months = {str(k): int(v) for k, v in ym.items()}
    else:
        d['date_min'] = None
        d['date_max'] = None
    d['date_parse_rate'] = round(date_rate, 4)
    d['months'] = months

    lead = 0
    if is_str and nn:
        lead = int(nonnull.astype(str).str.match(r'^0\d+$').sum())
    d['leading_zero_values'] = lead
    return d


def main():
    ap = argparse.ArgumentParser(description='补列级事实画像')
    ap.add_argument('--profile', required=True)
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    with open(a.profile, encoding='utf-8') as f:
        prof = json.load(f)
    errors = []
    for t in prof.get('tables', []):
        if t.get('error') or not t.get('n_cols'):
            continue
        try:
            df = read_table(t['_path'], t.get('sheet', ''))
            df.columns = [str(c).strip() for c in df.columns]
            col_prof = {}
            for c in df.columns:
                col_prof[c] = profile_col(df[c])
            for col in t.get('columns', []):
                col['profile'] = col_prof.get(col['name'], {})
            t['date_columns'] = [c for c, p in col_prof.items()
                                 if p.get('date_parse_rate', 0) >= 0.9]
            months = {}
            for p in col_prof.values():
                for k, v in p.get('months', {}).items():
                    months[k] = max(months.get(k, 0), v)
            t['months'] = dict(sorted(months.items()))
        except Exception as e:
            errors.append(f"{t.get('id')}: {e}")
    out = a.out or a.profile
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(prof, f, ensure_ascii=False, indent=2, default=str)
    n_cols = sum(len(t.get('columns', [])) for t in prof.get('tables', []))
    print(f"PROFILE: tables={len(prof.get('tables', []))} columns={n_cols} errors={len(errors)}")
    for e in errors:
        print(f"ISSUE: {e}")
    return 0 if not errors else 1


if __name__ == '__main__':
    sys.exit(main())
