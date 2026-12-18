#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""分析模块路由：先按数据能力与问题关键词选模块，再只对已选模块计算模型可用性。

规则：
  - 能力从 profile.json 的列名 regex 识别（不猜口径、不读业务值）；派生能力用 --assume 并写明假设
  - 模块 eligible = requires_any 任一组合全部满足；不满足 → skipped（如无 drg_group 时 drg 整块跳过）
  - 推荐顺序：问题关键词命中的 eligible 模块；无命中 → 全部 eligible（>1 时 needs_user_choice）
  - --select 只能选 eligible 模块，且必须带 --confirm "<用户原话>"；未确认只写提案
  - models_available 只对 selected 模块计算（不遍历未选模块的模型）

用法:
  python route_modules.py --dir <analysis_dir> [--question "..."] [--assume cap1,cap2]
  python route_modules.py --dir <analysis_dir> --question "..." --select revenue --confirm "用户确认原话"
退出码: 0=成功, 2=参数/选择非法/未确认
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime

import yaml

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(SCRIPT_DIR)
CATALOG = os.path.join(SKILL_ROOT, 'references', 'analysis_modules', 'catalog.yaml')
HQMS_MAP_PATH = os.path.join(SKILL_ROOT, 'references', 'domain', 'hqms_fields_2020.yaml')


def load_hqms_fields():
    """内置 HQMS 2020 接口字段预设（代码 -> 官方字段名），用于接口代码列的能力识别。"""
    if not os.path.isfile(HQMS_MAP_PATH):
        return {}
    try:
        doc = load_yaml(HQMS_MAP_PATH)
        return {str(k): str(v) for k, v in (doc.get('fields') or {}).items()}
    except Exception:
        return {}


def load_yaml(path):
    with open(path, encoding='utf-8') as f:
        return yaml.safe_load(f) or {}


def detect_capabilities(profile, catalog, hqms_map=None):
    """按列名 regex 识别能力；HQMS 2020 接口代码列用内置标准字段名参与匹配。"""
    hqms_map = hqms_map or {}
    caps_def = catalog.get('capabilities') or {}
    evidence = {}
    # (table_id, 展示名, 原始列名, 标准名, 是否附加标准名)
    names = []
    for t in profile.get('tables', []):
        tid = t.get('id', '?')
        for c in t.get('columns', []):
            raw = str(c.get('name', ''))
            std = c.get('standard_name') or hqms_map.get(raw)
            names.append((tid, raw, str(std) if std else ''))
    for cap, spec in caps_def.items():
        pats = spec.get('patterns') or []
        hits = []
        for tid, raw, std in names:
            ok_raw = any(re.search(p, raw, re.I) for p in pats)
            ok_std = bool(std) and any(re.search(p, std, re.I) for p in pats)
            if ok_raw or ok_std:
                label = f'{tid}.{raw}'
                if std and not ok_raw:
                    label += f'({std})'
                hits.append(label)
        if hits:
            evidence[cap] = hits
    return evidence


def check_requires(requires_any, caps):
    """任一备选组合全部满足 → eligible, []；否则返回每组缺口。"""
    reqs = requires_any or [[]]
    missing_sets = []
    for req in reqs:
        req = req or []
        miss = [c for c in req if c not in caps]
        if not miss:
            return True, []
        missing_sets.append(miss)
    return False, missing_sets


def main():
    ap = argparse.ArgumentParser(description='分析模块路由（先模块、后模型）')
    ap.add_argument('--dir', required=True)
    ap.add_argument('--question', default='')
    ap.add_argument('--assume', default='', help='已确认可派生的能力，逗号分隔')
    ap.add_argument('--select', default=None, help='选定模块 id，逗号分隔（必须配 --confirm）')
    ap.add_argument('--confirm', default='', help='用户确认原话')
    ap.add_argument('--out', default=None, help='默认 <dir>/modules.yaml')
    a = ap.parse_args()
    d = os.path.abspath(a.dir)
    prof_path = os.path.join(d, 'profile.json')
    if not os.path.isfile(prof_path):
        print('ROUTE: FAIL 缺少 profile.json（先运行 inspect_tables.py）')
        return 2
    with open(prof_path, encoding='utf-8') as f:
        profile = json.load(f)
    catalog = load_yaml(CATALOG)
    caps_def = catalog.get('capabilities') or {}

    cap_evidence = detect_capabilities(profile, catalog, load_hqms_fields())
    assumed = [x.strip() for x in a.assume.split(',') if x.strip()]
    unknown = [x for x in assumed if x not in caps_def]
    if unknown:
        print(f'ROUTE: FAIL 未知能力: {unknown}（可选: {sorted(caps_def)}）')
        return 2
    caps = set(cap_evidence) | set(assumed)
    for x in assumed:
        cap_evidence.setdefault(x, []).append('assumed(用户确认/派生规则)')

    modules = catalog.get('modules') or []
    models_cat = catalog.get('models') or {}
    q = (a.question or '').lower()

    evaluated = []
    for m in modules:
        ok, miss_sets = check_requires(m.get('requires_any'), caps)
        hits = [kw for kw in (m.get('keywords') or []) if str(kw).lower() in q] if q else []
        evaluated.append({
            'meta': m, 'eligible': ok, 'missing_sets': miss_sets, 'hits': hits,
        })
    eligible = [e for e in evaluated if e['eligible']]
    hit_eligible = [e for e in eligible if e['hits']]
    if hit_eligible:
        proposed = [e['meta']['id'] for e in hit_eligible]
        needs_choice = False
    else:
        proposed = [e['meta']['id'] for e in eligible]
        needs_choice = len(eligible) > 1

    by_id = {e['meta']['id']: e for e in evaluated}
    selected = proposed
    user_confirmed = False
    confirm_quote = ''
    if a.select is not None:
        sel = [x.strip() for x in a.select.split(',') if x.strip()]
        if not sel:
            print('ROUTE: FAIL --select 为空')
            return 2
        for mid in sel:
            if mid not in by_id:
                print(f'ROUTE: FAIL 未知模块: {mid}（可选: {[e["meta"]["id"] for e in evaluated]}）')
                return 2
            if not by_id[mid]['eligible']:
                miss = by_id[mid]['missing_sets']
                print(f'ROUTE: FAIL 模块 {mid} 数据不满足（missing={miss}）；不得选择不可用模块')
                return 2
        if not a.confirm.strip():
            print('ROUTE: FAIL --select 必须同时提供 --confirm "<用户确认原话>"')
            return 2
        selected = sel
        user_confirmed = True
        confirm_quote = a.confirm.strip()

    models_available = {}
    for e in evaluated:
        mid = e['meta']['id']
        if mid not in selected:
            continue
        avail = []
        for model_id in e['meta'].get('models') or []:
            spec = models_cat.get(model_id)
            if not spec:
                avail.append({'id': model_id, 'available': False, 'missing': ['<catalog 未定义>']})
                continue
            req = spec.get('requires') or []
            miss = [c for c in req if c not in caps]
            rec_miss = [c for c in (spec.get('recommended') or []) if c not in caps]
            avail.append({
                'id': model_id, 'name': spec.get('name', ''),
                'available': not miss, 'missing': miss,
                'recommended_missing': rec_miss,
            })
        models_available[mid] = avail

    out_modules = []
    for e in evaluated:
        m = e['meta']
        mid = m['id']
        if e['eligible']:
            status = 'eligible_selected' if mid in selected else 'eligible_unselected'
            reason = ''
        else:
            status = 'skipped'
            reason = '数据不满足，缺失能力组合: ' + str(e['missing_sets'])
        out_modules.append({
            'id': mid, 'name': m.get('name', ''), 'status': status,
            'reason': reason, 'missing_sets': e['missing_sets'],
            'recommended': mid in proposed,
            'keyword_hits': e['hits'],
            'doc': m.get('doc', ''),
            'models': m.get('models') or [],
        })

    out = {
        'generated_at': datetime.now().isoformat(timespec='seconds'),
        'catalog_version': catalog.get('version', ''),
        'question': a.question,
        'capabilities': {k: cap_evidence.get(k, []) for k in sorted(cap_evidence)},
        'assumed_capabilities': assumed,
        'modules': out_modules,
        'proposed': proposed,
        'selected': selected,
        'needs_user_choice': needs_choice,
        'user_confirmed': user_confirmed,
        'confirm_quote': confirm_quote,
        'models_available': models_available,
    }
    out_path = a.out or os.path.join(d, 'modules.yaml')
    with open(out_path, 'w', encoding='utf-8') as f:
        yaml.safe_dump(out, f, allow_unicode=True, sort_keys=False)

    print('ROUTE: capabilities=' + ','.join(sorted(caps)) if caps else 'ROUTE: capabilities=(none)')
    if assumed:
        print('ROUTE: assumed=' + ','.join(assumed))
    for om in out_modules:
        if om['status'] == 'skipped':
            print(f"ROUTE: module={om['id']} status=skipped missing={om['missing_sets']}")
        else:
            print(f"ROUTE: module={om['id']} status={om['status']} keyword_hits={om['keyword_hits']}")
    for mid, avail in models_available.items():
        n_ok = sum(1 for x in avail if x['available'])
        print(f'ROUTE: models_available[{mid}]={n_ok}/{len(avail)}')
        for x in avail:
            if not x['available']:
                print(f"  MODEL_SKIP: {x['id']} {x['name']} missing={x['missing']}")
    print(f"ROUTE: selected={','.join(selected) or '(none)'} user_confirmed={user_confirmed} "
          f"needs_user_choice={needs_choice}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
