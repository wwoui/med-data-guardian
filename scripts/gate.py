#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""强门禁状态机：按阶段校验分析目录的强制工件，不过不许进入下一步/交付。

用法:
  python gate.py --dir <analysis_dir> --stage S1|S2|S3|S4|S5|S6|final
退出码: 0=PASS, 2=工件缺失/口径未确认/锚点不实/覆盖不足, 3=已计算但校验未过
每次运行追加日志到 <analysis_dir>/gate_log.jsonl。
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime

import yaml

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(SCRIPT_DIR)


def load_yaml(path):
    if not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8') as f:
        return yaml.safe_load(f)


def run_script(name, args, cwd=None):
    cmd = [sys.executable, os.path.join(SCRIPT_DIR, name)] + args
    p = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8',
                       errors='replace', cwd=cwd)
    out = (p.stdout or '') + (p.stderr or '')
    return p.returncode, out.strip()


def fail(code, stage, reasons):
    print(f'GATE: stage={stage} status=FAIL exit={code}')
    for r in reasons:
        print(f'REASON: {r}')
    return code


def pass_(stage, detail=''):
    print(f'GATE: stage={stage} status=PASS' + (f' {detail}' if detail else ''))
    return 0


def check_profile(d):
    p = os.path.join(d, 'profile.json')
    if not os.path.isfile(p):
        return None, ['缺少 profile.json（先运行 inspect_tables.py + profile_columns.py）']
    try:
        with open(p, encoding='utf-8') as f:
            prof = json.load(f)
    except Exception as e:
        return None, [f'profile.json 解析失败: {e}']
    return prof, []


def stage_s1(d):
    prof, issues = check_profile(d)
    if issues:
        return 2, issues
    tables = prof.get('tables') or []
    if not tables:
        return 2, ['profile.json 没有任何表']
    for t in tables:
        if t.get('error'):
            issues.append(f"表 {t.get('id')} 读取失败: {t['error']}")
        if t.get('n_rows', 0) <= 0 or t.get('n_cols', 0) <= 0:
            issues.append(f"表 {t.get('id')} 为空 rows={t.get('n_rows')} cols={t.get('n_cols')}")
        cols = t.get('columns') or []
        if cols and not (cols[0].get('profile')):
            issues.append(f"表 {t.get('id')} 缺少列画像（先运行 profile_columns.py）")
    qp = os.path.join(d, 'quality.yaml')
    if not os.path.isfile(qp):
        issues.append('缺少 quality.yaml（数据质量体检）')
        return (2, issues) if issues else (2, ['缺少 quality.yaml'])
    try:
        q = load_yaml(qp) or {}
    except Exception as e:
        return 2, [f'quality.yaml 解析失败: {e}']
    for k in ('blocking', 'warnings', 'info', 'user_ack'):
        if k not in q:
            issues.append(f'quality.yaml 缺少键 {k}')
    blocking = q.get('blocking') or []
    ack = ((q.get('user_ack') or {}).get('blocking') or [])
    for i, b in enumerate(blocking):
        btxt = b if isinstance(b, str) else str(b.get('issue') or b.get('detail') or b)
        matched = False
        for ack_item in ack:
            if not isinstance(ack_item, dict):
                continue
            aissue = str(ack_item.get('issue') or '').strip()
            aresp = str(ack_item.get('user_response') or '').strip()
            if aissue and aresp and (aissue in btxt or btxt in aissue or aissue == btxt):
                matched = True
                break
        if not matched:
            issues.append(f'阻断项未获用户确认(ack): {btxt[:60]}')
    if issues:
        return 2, issues
    return 0, [f"tables={len(tables)} blocking_acked={len(ack)}"]


def stage_route(d):
    """模块路由门禁：先判大方向，未确认/未选/选了不可用模块都拦住。"""
    mods = load_yaml(os.path.join(d, 'modules.yaml'))
    if mods is None:
        return 2, ['缺少 modules.yaml（先运行 route_modules.py 做模块路由）']
    issues = []
    if mods.get('user_confirmed') is not True:
        issues.append('模块路由未经用户确认（需 route_modules.py --select ... --confirm "用户原话"）')
    selected = mods.get('selected') or []
    if not selected:
        issues.append('未选择任何分析模块（selected 为空）')
    by_id = {m.get('id'): m for m in mods.get('modules') or []}
    avail = mods.get('models_available') or {}
    for mid in selected:
        if mid not in by_id:
            issues.append(f'selected 模块不存在于 modules: {mid}')
            continue
        st = str(by_id[mid].get('status') or '')
        if st == 'skipped' or 'selected' not in st:
            issues.append(f'模块 {mid} 状态为 {st}（未通过数据门槛/未选中），不得选择')
        if mid not in avail:
            issues.append(f'模块 {mid} 缺少 models_available（只允许对已选模块计算）')
    if issues:
        return 2, issues
    n_skip = sum(1 for m in by_id.values() if m.get('status') == 'skipped')
    return 0, [f"selected={','.join(selected)} skipped={n_skip}"]


def stage_s2(d):
    prof, issues = check_profile(d)
    if issues:
        return 2, issues
    cols_by_table = {t['id']: {c['name'] for c in t.get('columns', [])}
                     for t in prof.get('tables', [])}
    fm = load_yaml(os.path.join(d, 'field_map.yaml'))
    if fm is None:
        return 2, ['缺少 field_map.yaml']
    fields = fm.get('fields') or []
    if not fields:
        return 2, ['field_map.yaml 缺少 fields']
    req = ('concept', 'table', 'column', 'role', 'evidence', 'confidence', 'confirmed_by_user')
    for i, f in enumerate(fields):
        tag = f"[fields[{i}] {f.get('concept', '?')}]"
        miss = [k for k in req if k not in f]
        if miss:
            issues.append(f'{tag} 缺少键 {miss}')
            continue
        if f['table'] not in cols_by_table:
            issues.append(f"{tag} table 不在 profile: {f['table']}")
        elif f['column'] not in cols_by_table[f['table']]:
            issues.append(f"{tag} column 不在表: {f['column']}")
        conf = str(f.get('confidence')).lower()
        if conf not in ('high', 'medium'):
            issues.append(f'{tag} confidence={conf}（low/非法禁止使用）')
        if conf == 'medium' and f.get('confirmed_by_user') is not True:
            issues.append(f'{tag} medium 置信度未经用户确认')
        if not str(f.get('evidence') or '').strip():
            issues.append(f'{tag} evidence 为空')
    if issues:
        return 2, issues
    return 0, [f'fields={len(fields)}']


def stage_s3(d):
    prof, issues = check_profile(d)
    if issues:
        return 2, issues
    tables = {t['id']: {c['name'] for c in t.get('columns', [])}
              for t in prof.get('tables', [])}
    cal = load_yaml(os.path.join(d, 'caliber.yaml'))
    if cal is None:
        return 2, ['缺少 caliber.yaml']
    metrics = cal.get('metrics') or []
    if not metrics:
        return 2, ['caliber.yaml 没有 metrics']
    req = ('id', 'name', 'numerator', 'denominator', 'scope', 'grouping', 'dedup', 'status')
    for m in metrics:
        mid = m.get('id', '?')
        miss = [k for k in req if k not in m]
        if miss:
            issues.append(f'[{mid}] 缺少键 {miss}')
            continue
        status = str(m.get('status')).lower()
        if status not in ('confirmed', 'local', 'reference'):
            issues.append(f'[{mid}] status={status}（待确认/非法，禁止进入计算）')
        num = m.get('numerator')
        if not isinstance(num, dict) or not num.get('table') or not num.get('column'):
            issues.append(f'[{mid}] numerator 必须写清 table + column')
        elif num['table'] not in tables or num['column'] not in tables[num['table']]:
            issues.append(f"[{mid}] numerator 字段不存在: {num.get('table')}.{num.get('column')}")
        den = m.get('denominator')
        if den is not None:
            if not isinstance(den, dict) or not den.get('table') or not den.get('column'):
                issues.append(f'[{mid}] denominator 必须写清 table + column')
            elif den['table'] not in tables or den['column'] not in tables[den['table']]:
                issues.append(f"[{mid}] denominator 字段不存在: {den.get('table')}.{den.get('column')}")
        scope = m.get('scope')
        if not isinstance(scope, dict):
            issues.append(f'[{mid}] scope 必须是对象')
        else:
            df_ref = scope.get('date_field')
            if not df_ref:
                issues.append(f'[{mid}] scope 缺少 date_field')
            elif isinstance(df_ref, dict):
                if not df_ref.get('table') or not df_ref.get('column'):
                    issues.append(f'[{mid}] scope.date_field 必须写清 table + column')
                elif df_ref['table'] not in tables or df_ref['column'] not in tables[df_ref['table']]:
                    issues.append(f"[{mid}] scope.date_field 字段不存在: {df_ref}")
        for j, p in enumerate(m.get('params') or []):
            if not isinstance(p, dict):
                issues.append(f'[{mid}].params[{j}] 必须是对象')
                continue
            missp = [k for k in ('lookup', 'sheet', 'key_col', 'value_col')
                     if not str(p.get(k) or '').strip()]
            if missp:
                issues.append(f'[{mid}].params[{j}] 缺少 {missp}（参数取哪表哪列）')
        dev = m.get('deviation')
        if dev is not None:
            if not isinstance(dev, dict) or dev.get('approved_by_user') is not True \
                    or not str(dev.get('reason') or '').strip():
                issues.append(f'[{mid}] 偏离内置规范须 deviation.approved_by_user=true 且有 reason')
        if not m.get('anchors'):
            issues.append(f'[{mid}] 缺少 anchors')
    # 原文锚点实名校验（独立脚本）
    code, out = run_script('verify_anchor.py', ['--caliber', os.path.join(d, 'caliber.yaml'),
                                                '--skill-root', SKILL_ROOT, '--analysis-dir', d])
    if code != 0:
        issues += [ln for ln in out.splitlines() if ln.startswith('ISSUE')]
    if issues:
        return 2, issues
    return 0, [f'metrics={len(metrics)}']


def stage_s4(d):
    plan = load_yaml(os.path.join(d, 'plan.yaml'))
    if plan is None:
        return 2, ['缺少 plan.yaml（分析方案）']
    issues = []
    if not str(plan.get('question') or '').strip():
        issues.append('plan.yaml 缺少 question')
    atype = str(plan.get('analysis_type') or '').lower()
    if atype not in ('describe', 'comparison', 'trend', 'attribution', 'profile', 'other'):
        issues.append(f'analysis_type 非法: {atype}')
    if plan.get('user_confirmed') is not True:
        issues.append('分析方案未经用户确认（user_confirmed: true）')
    cal = load_yaml(os.path.join(d, 'caliber.yaml')) or {}
    cal_ids = {m.get('id') for m in cal.get('metrics') or []}
    mids = plan.get('metrics') or []
    if not mids:
        issues.append('plan.metrics 为空')
    for mid in mids:
        if mid not in cal_ids:
            issues.append(f'plan 引用了 caliber 中不存在的指标: {mid}')
    if len(mids) > 5:
        issues.append(f'一次分析指标数 {len(mids)} > 5（先做小粒度交付：≤5 个关键指标）')
    dims = plan.get('dimensions') or []
    fm = load_yaml(os.path.join(d, 'field_map.yaml')) or {}
    concepts = {f.get('concept') for f in fm.get('fields') or []}
    for dim in dims:
        if dim not in concepts:
            issues.append(f'维度未在 field_map 登记: {dim}')
    if 'limitations' not in plan:
        issues.append('plan.yaml 缺少 limitations（哪怕写 []）')

    # 模块路由与模型门槛（先模块、后模型；未选模块不得引用其模型）
    mods = load_yaml(os.path.join(d, 'modules.yaml'))
    cat = load_yaml(os.path.join(SKILL_ROOT, 'references', 'analysis_modules', 'catalog.yaml')) or {}
    cat_mods = {m.get('id'): m for m in cat.get('modules') or []}
    plan_modules = plan.get('modules')
    models_used = plan.get('models_used')
    if mods is None:
        issues.append('缺少 modules.yaml（先运行 route_modules.py 做模块路由）')
    else:
        if mods.get('user_confirmed') is not True:
            issues.append('modules.yaml 未经用户确认（user_confirmed: true）')
        sel = mods.get('selected') or []
        if not sel:
            issues.append('modules.yaml selected 为空')
        if not isinstance(plan_modules, list) or set(plan_modules) != set(sel):
            issues.append(f'plan.modules 必须等于 modules.yaml selected（plan={plan_modules} selected={sel}）')
        mod_by_id = {m.get('id'): m for m in mods.get('modules') or []}
        avail = mods.get('models_available') or {}
        for sm in sel:
            if sm not in cat_mods:
                issues.append(f'modules.yaml 含未知模块: {sm}')
                continue
            entry_m = mod_by_id.get(sm) or {}
            st = str(entry_m.get('status') or '')
            if st == 'skipped' or 'selected' not in st:
                issues.append(f'模块 {sm} 状态为 {st}（不可用）')
            if sm not in avail:
                issues.append(f'模块 {sm} 缺少 models_available')
        if not isinstance(models_used, list):
            issues.append('plan.yaml 缺少 models_used 列表（没有用模型写 []）')
        else:
            allowed = set()
            for sm in sel:
                allowed |= set((cat_mods.get(sm) or {}).get('models') or [])
            for used in models_used:
                if used not in allowed:
                    issues.append(f'models_used 引用了未选模块不含的模型: {used}')
                    continue
                entry = None
                for sm in sel:
                    for x in (avail.get(sm) or []):
                        if x.get('id') == used:
                            entry = x
                if not entry or entry.get('available') is not True:
                    issues.append(f'模型 {used} 数据门槛不满足/未计算（missing={(entry or {}).get("missing")}）')
    if issues:
        return 2, issues
    code, out = run_script('check_coverage.py', ['--dir', d])
    if code != 0:
        issues += [ln for ln in out.splitlines() if ln.startswith('ISSUE')]
        return 2, issues or ['覆盖度检查失败']
    return 0, [f'metrics={len(mids)} dims={len(dims)}']


def stage_s5(d):
    issues = []
    code_dir = os.path.join(d, 'code')
    pys = []
    if os.path.isdir(code_dir):
        for root, _, names in os.walk(code_dir):
            pys += [os.path.join(root, n) for n in names if n.endswith('.py')]
    if not pys:
        issues.append('code/ 下没有 .py 分析代码')
    outdir = os.path.join(d, 'outputs')
    if not os.path.isdir(outdir) or not [f for f in os.listdir(outdir)
                                         if not f.startswith('.')]:
        issues.append('outputs/ 为空（没有产物）')
    if not os.path.isfile(os.path.join(d, 'funnel.json')):
        issues.append('缺少 funnel.json（每步筛选行数）')
    if issues:
        return 2, issues
    fails = []
    for script, args in (('verify_provenance.py', ['--dir', d]),
                         ('verify_delivery.py', ['--dir', d])):
        code, out = run_script(script, args)
        if code != 0:
            fails += [f'{script}: {ln}' for ln in out.splitlines()
                      if ln.startswith(('ISSUE', 'WARN', 'PROVENANCE', 'DELIVERY'))]
    for fn in sorted(os.listdir(outdir)):
        if fn.lower().endswith('.xlsx') and not fn.startswith('~$'):
            code, out = run_script('verify_xlsx_semantics.py',
                                   [os.path.join(outdir, fn)])
            if code != 0:
                fails += [f'verify_xlsx_semantics({fn}): {ln}' for ln in out.splitlines()
                          if ln.startswith(('ISSUE', 'RESULT'))]
    if fails:
        return 3, fails
    return 0, [f'code_files={len(pys)} outputs={len(os.listdir(outdir))}']


def stage_s6(d):
    issues = []
    for name in ('report.yaml', 'report.md', 'outputs/refs.json'):
        if not os.path.isfile(os.path.join(d, name)):
            issues.append(f'缺少 {name}')
    if issues:
        return 2, issues
    fails = []
    for script, args in (('verify_trace.py', ['--dir', d]),
                         ('verify_repro.py', ['--dir', d, '--check'])):
        code, out = run_script(script, args)
        if code != 0:
            fails += [f'{script}: {ln}' for ln in out.splitlines()
                      if ln.startswith(('ISSUE', 'TRACE', 'REPRO', 'RESULT'))]
    if fails:
        return 3, fails
    return 0, ['trace+repro PASS']


STAGES = [('S1', stage_s1), ('route', stage_route), ('S2', stage_s2),
          ('S3', stage_s3), ('S4', stage_s4), ('S5', stage_s5), ('S6', stage_s6)]


def main():
    ap = argparse.ArgumentParser(description='分析目录强门禁')
    ap.add_argument('--dir', required=True)
    ap.add_argument('--stage', required=True,
                    choices=['S1', 'route', 'S2', 'S3', 'S4', 'S5', 'S6', 'final'])
    a = ap.parse_args()
    d = os.path.abspath(a.dir)
    if not os.path.isdir(d):
        return fail(2, a.stage, [f'分析目录不存在: {d}'])
    rc = 0
    logs = []
    if a.stage == 'final':
        for name, fn in STAGES:
            code, reasons = fn(d)
            logs.append((name, code, reasons))
            if code != 0:
                rc = code
                print(f'GATE: stage={name} status=FAIL exit={code}')
                for r in reasons:
                    print(f'REASON: {r}')
                break
            print(f'GATE: stage={name} status=PASS ' + '; '.join(reasons))
        if rc == 0:
            print('GATE: FINAL status=PASS stages=S1,route,S2..S6')
    else:
        fn = dict(STAGES)[a.stage]
        rc, reasons = fn(d)
        if rc == 0:
            print(f'GATE: stage={a.stage} status=PASS ' + '; '.join(reasons))
        else:
            rc = fail(rc, a.stage, reasons)
        logs.append((a.stage, rc, reasons))
    # 落日志（失败也记）
    try:
        with open(os.path.join(d, 'gate_log.jsonl'), 'a', encoding='utf-8') as f:
            f.write(json.dumps({
                'ts': datetime.now().isoformat(timespec='seconds'),
                'stage': a.stage, 'exit': rc, 'results': logs,
            }, ensure_ascii=False) + '\n')
    except Exception:
        pass
    return rc


if __name__ == '__main__':
    sys.exit(main())
