#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据表盘点：列出所有文件/sheet 的表结构、行数、列、样本与原表异常。

只做事实记录（不改数据、不判业务口径）：
  - 文件/sheet 清单、行列数、列名/类型/缺失/唯一值数
  - 前 3 行原始值、合计行候选、合并单元格、多级/重复表头可疑
用法:
  python inspect_tables.py <文件或目录...> --out <profile.json>
"""
import argparse
import json
import os
import sys
from datetime import datetime

import pandas as pd

try:
    import yaml
except Exception:
    yaml = None

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(SCRIPT_DIR)
HQMS_MAP_PATH = os.path.join(SKILL_ROOT, 'references', 'domain', 'hqms_fields_2020.yaml')


def load_hqms_fields():
    """加载内置 HQMS 2020 接口字段预设（代码->官方字段名）；失败时返回空表。"""
    if yaml is None or not os.path.isfile(HQMS_MAP_PATH):
        return {}
    try:
        with open(HQMS_MAP_PATH, encoding='utf-8') as f:
            doc = yaml.safe_load(f) or {}
        return {str(k): str(v) for k, v in (doc.get('fields') or {}).items()}
    except Exception:
        return {}


HQMS_FIELDS = load_hqms_fields()

EXTS = ('.xlsx', '.xls', '.csv', '.parquet')
TOTAL_TOKENS = ('合计', '总计', '小计', '合计：', '总计：', 'Total', 'TOTAL')


def iter_files(paths):
    for p in paths:
        if os.path.isdir(p):
            for n in sorted(os.listdir(p)):
                fp = os.path.join(p, n)
                if os.path.isfile(fp) and n.lower().endswith(EXTS) and not n.startswith('~$'):
                    yield fp
        elif os.path.isfile(p):
            yield p


def scrub(v):
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except Exception:
        pass
    if isinstance(v, (int, float, str, bool)):
        if isinstance(v, float) and v != v:
            return None
        return v
    return str(v)


def find_total_rows(df):
    hits = []
    n = len(df)
    if n == 0 or len(df.columns) == 0:
        return hits
    cols = list(df.columns)
    for i in range(max(0, n - 10), n):
        row = df.iloc[i]
        for c in cols[:3]:
            s = str(row[c]).strip()
            if s in TOTAL_TOKENS or s.startswith(('合计', '总计')):
                hits.append(int(i))
                break
    return hits


def analyze_df(df, path, sheet, has_merged=False):
    df = df.copy()
    df.columns = [str(c).strip() if str(c) != 'nan' else 'Unnamed' for c in df.columns]
    cols = []
    for c in df.columns:
        s = df[c]
        entry = {
            'name': c,
            'dtype': str(s.dtype),
            'null_count': int(s.isna().sum()),
            'n_unique': int(s.nunique(dropna=True)),
        }
        std = HQMS_FIELDS.get(str(c))
        if std:
            entry['standard_name'] = std
            entry['standard_code'] = 'HQMS-2020'
        cols.append(entry)
    dup = len(set(df.columns)) != len(df.columns)
    unnamed = any(c.startswith('Unnamed') or c == '' for c in df.columns)
    head = [[scrub(v) for v in row] for row in df.head(3).itertuples(index=False, name=None)]
    tid = f"{os.path.basename(path)}::{sheet}" if sheet else os.path.basename(path)
    return {
        'id': tid,
        'file': os.path.basename(path),
        '_path': os.path.abspath(path),
        'sheet': sheet or '',
        'n_rows': int(len(df)),
        'n_cols': int(len(df.columns)),
        'columns': cols,
        'head': head,
        'suspected_total_rows': find_total_rows(df),
        'has_merged_cells': bool(has_merged),
        'multilevel_header_suspect': bool(dup or unnamed),
    }


def inspect_xlsx(path):
    merged = {}
    try:
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=False, data_only=True)
        for ws in wb.worksheets:
            try:
                merged[ws.title] = len(ws.merged_cells.ranges)
            except Exception:
                merged[ws.title] = 0
        wb.close()
    except Exception:
        merged = {}
    xls = pd.read_excel(path, sheet_name=None)
    out = []
    for sheet, df in xls.items():
        out.append(analyze_df(df, path, sheet, has_merged=merged.get(sheet, 0) > 0))
    return out


def inspect_csv(path):
    last = None
    for enc in ('utf-8-sig', 'utf-8', 'gb18030'):
        try:
            df = pd.read_csv(path, encoding=enc)
            return [analyze_df(df, path, '')]
        except UnicodeDecodeError as e:
            last = e
    raise last


def inspect_parquet(path):
    return [analyze_df(pd.read_parquet(path), path, '')]


def main():
    ap = argparse.ArgumentParser(description='盘点数据表结构与异常（只读，不判业务口径）')
    ap.add_argument('paths', nargs='+')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    files = list(iter_files(a.paths))
    if not files:
        print('INSPECT: FAIL no input files found', file=sys.stderr)
        return 2
    tables = []
    for fp in files:
        try:
            ext = os.path.splitext(fp)[1].lower()
            if ext in ('.xlsx', '.xls'):
                tables += inspect_xlsx(fp)
            elif ext == '.csv':
                tables += inspect_csv(fp)
            elif ext == '.parquet':
                tables += inspect_parquet(fp)
        except Exception as e:
            tables.append({
                'id': os.path.basename(fp), 'file': os.path.basename(fp),
                '_path': os.path.abspath(fp), 'sheet': '',
                'n_rows': 0, 'n_cols': 0, 'columns': [], 'head': [],
                'suspected_total_rows': [], 'has_merged_cells': False,
                'multilevel_header_suspect': False, 'error': str(e),
            })
    out = {
        'generated_at': datetime.now().isoformat(timespec='seconds'),
        'inputs': [os.path.abspath(f) for f in files],
        'tables': tables,
    }
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2, default=str)
    print(f"INSPECT: files={len(files)} tables={len(tables)} "
          f"rows={sum(t['n_rows'] for t in tables)}")
    for t in tables:
        flags = []
        if t.get('suspected_total_rows'):
            flags.append(f"合计行候选={t['suspected_total_rows']}")
        if t.get('has_merged_cells'):
            flags.append('含合并单元格')
        if t.get('multilevel_header_suspect'):
            flags.append('多级/重复表头可疑')
        if t.get('error'):
            flags.append('读取失败:' + t['error'])
        print(f"  TABLE: {t['id']} rows={t['n_rows']} cols={t['n_cols']} {'; '.join(flags)}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
