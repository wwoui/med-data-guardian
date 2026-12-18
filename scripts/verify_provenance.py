#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""字段来源校验（防 A/C/F 类：就近取用、没读完整定义、参数取错列）。

检查：
  1. field_map.yaml 的每条映射：必填键齐、table/column 真实存在于 profile.json、
     confidence ∈ {high, medium}（low 直接 FAIL）；medium 需 confirmed_by_user: true。
  2. caliber.yaml 声明的每个字段（numerator/denominator/date_field/params）
     必须在 field_map 中有映射；params 必须写清 lookup/sheet/key_col/value_col。
  3. 代码 code/**/*.py 中通过 df["列"] 形式实际读取的「真实列名」必须都已登记在 field_map；
     规格卡声明的列必须在代码里出现过（防规格与代码两张皮）。

用法: python verify_provenance.py --dir <analysis_dir>
输出: PROVENANCE: mapped=n required=m used_real=k / ISSUE / RESULT
退出码: 0=PASS, 3=FAIL
"""
import argparse
import ast
import json
import os
import sys

import yaml

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

REQUIRED_FIELD_KEYS = ('concept', 'table', 'column', 'role', 'evidence',
                       'confidence', 'confirmed_by_user')
PARAM_KEYS = ('lookup', 'sheet', 'key_col', 'value_col')


def load_yaml(path):
    if not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8') as f:
        return yaml.safe_load(f)


def spec_pairs(caliber):
    """收集规格卡里声明用到的 (table, column) 与参数定义。"""
    pairs, problems = [], []
    for m in (caliber or {}).get('metrics') or []:
        mid = m.get('id', '?')
        for key in ('numerator', 'denominator'):
            ref = m.get(key)
            if ref is None:
                continue
            if not isinstance(ref, dict) or not ref.get('table') or not ref.get('column'):
                problems.append(f"[{mid}] {key} 必须写清 table + column")
            else:
                pairs.append((ref['table'], ref['column'], f"{mid}.{key}"))
        scope = m.get('scope') or {}
        df_ref = scope.get('date_field')
        if isinstance(df_ref, dict):
            if not df_ref.get('table') or not df_ref.get('column'):
                problems.append(f"[{mid}] scope.date_field 必须写清 table + column")
            else:
                pairs.append((df_ref['table'], df_ref['column'], f"{mid}.scope.date_field"))
        elif df_ref:
            # 允许字符串形式只在 field_map 的 concept 里查找
            pass
        for j, p in enumerate(m.get('params') or []):
            if not isinstance(p, dict):
                problems.append(f"[{mid}].params[{j}] 必须是对象")
                continue
            miss = [k for k in PARAM_KEYS if not str(p.get(k) or '').strip()]
            if miss:
                problems.append(f"[{mid}].params[{j}] 缺少 {miss}（必须写清取哪张表哪一列）")
    return pairs, problems


def collect_code_literals(code_dir):
    literals = set()
    files = []
    for root, _, names in os.walk(code_dir):
        for n in sorted(names):
            if n.endswith('.py'):
                fp = os.path.join(root, n)
                files.append(fp)
                try:
                    with open(fp, encoding='utf-8') as f:
                        tree = ast.parse(f.read())
                except Exception:
                    continue
                for node in ast.walk(tree):
                    if isinstance(node, ast.Subscript):
                        sl = node.slice
                        if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
                            literals.add(sl.value)
                        elif isinstance(sl, ast.Tuple):
                            for el in sl.elts:
                                if isinstance(el, ast.Constant) and isinstance(el.value, str):
                                    literals.add(el.value)
    return files, literals


def main():
    ap = argparse.ArgumentParser(description='校验字段来源与代码读取列')
    ap.add_argument('--dir', required=True)
    a = ap.parse_args()
    d = a.dir
    issues = []
    with open(os.path.join(d, 'profile.json'), encoding='utf-8') as f:
        prof = json.load(f)
    tables = {t['id']: t for t in prof.get('tables', [])}
    cols_by_table = {tid: {c['name'] for c in t.get('columns', [])} for tid, t in tables.items()}
    all_real_cols = set().union(*cols_by_table.values()) if cols_by_table else set()

    fp = os.path.join(d, 'field_map.yaml')
    fm = load_yaml(fp) or {}
    fields = fm.get('fields') or []
    if not fields:
        issues.append('field_map.yaml 缺少 fields')
    mapped = {}  # (table,column) -> concept
    mapping_by_col = {}
    for i, f in enumerate(fields):
        tag = f"[fields[{i}] {f.get('concept', '?')}]"
        miss = [k for k in REQUIRED_FIELD_KEYS if k not in f]
        if miss:
            issues.append(f"{tag} 缺少字段 {miss}")
            continue
        tid, col = f['table'], f['column']
        if tid not in cols_by_table:
            issues.append(f"{tag} table 不在 profile.json: {tid}")
            continue
        if col not in cols_by_table[tid]:
            issues.append(f"{tag} column 不在表 {tid}: {col}")
            continue
        conf = str(f.get('confidence')).lower()
        if conf not in ('high', 'medium'):
            issues.append(f"{tag} confidence={conf}（low 或非法，禁止使用）")
        if conf == 'medium' and f.get('confirmed_by_user') is not True:
            issues.append(f"{tag} confidence=medium 但未 confirmed_by_user")
        if not str(f.get('evidence') or '').strip():
            issues.append(f"{tag} evidence 为空")
        mapped[(tid, col)] = f['concept']
        mapping_by_col.setdefault(col, set()).add(tid)

    cal = load_yaml(os.path.join(d, 'caliber.yaml')) or {}
    pairs, problems = spec_pairs(cal)
    issues.extend(problems)
    required_cols = set()
    for tid, col, where in pairs:
        required_cols.add(col)
        if (tid, col) not in mapped:
            issues.append(f"[{where}] 字段 {tid}.{col} 未在 field_map 登记")
    # 字符串形式 date_field（概念名）须能在 field_map concept 中找到
    concepts = {f.get('concept') for f in fields}
    for m in cal.get('metrics') or []:
        scope = m.get('scope') or {}
        df_ref = scope.get('date_field')
        if isinstance(df_ref, str) and df_ref and df_ref not in concepts:
            issues.append(f"[{m.get('id')}] scope.date_field 概念未在 field_map: {df_ref}")

    code_dir = os.path.join(d, 'code')
    code_files, literals = collect_code_literals(code_dir)
    if not code_files:
        issues.append('code/ 下没有 .py 文件')
    used_real = literals & all_real_cols
    unregistered = sorted(used_real - set(mapping_by_col.keys()))
    if unregistered:
        issues.append(f"代码读取了未登记列: {unregistered}")
    missing_in_code = sorted(c for c in required_cols if c not in literals)
    if missing_in_code:
        issues.append(f"规格卡声明列在代码中未出现: {missing_in_code}")

    print(f"PROVENANCE: mapped={len(mapped)} required={len(required_cols)} "
          f"code_files={len(code_files)} used_real={len(used_real)}")
    for x in issues:
        print(f"ISSUE: {x}")
    print('RESULT: ' + ('FAIL' if issues else 'PASS'))
    return 3 if issues else 0


if __name__ == '__main__':
    sys.exit(main())
