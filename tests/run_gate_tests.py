#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""门禁正向/负向自测：用合成数据跑通 S1–S6，并证明每类护栏真的会失败。

运行: python tests/run_gate_tests.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

import pandas as pd
import yaml

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(TESTS_DIR)
SCRIPTS = os.path.join(SKILL, 'scripts')
PY = sys.executable
RESULTS = []


def run(script, args, cwd=None, env=None):
    e = os.environ.copy()
    if env:
        e.update(env)
    p = subprocess.run([PY, os.path.join(SCRIPTS, script)] + args,
                       capture_output=True, text=True, encoding='utf-8',
                       errors='replace', cwd=cwd, env=e)
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def wy(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        yaml.safe_dump(obj, f, allow_unicode=True, sort_keys=False)


def check(name, cond, detail=''):
    RESULTS.append((name, bool(cond), detail))
    print(('PASS' if cond else 'FAIL') + ' ' + name + ('' if cond else f'\n  detail: {detail[:1500]}'))


CODE = '''# -*- coding: utf-8 -*-
# 对应口径卡: caliber.yaml M1/M2；字段映射: field_map.yaml v1
import json
import os

import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, '..', 'data')
OUT = os.path.join(BASE, 'outputs')
os.makedirs(OUT, exist_ok=True)

frames = []
for name in ['2026-08.csv', '2026-09.csv']:
    df = pd.read_csv(os.path.join(DATA, name))
    frames.append(df)
all_df = pd.concat(frames, ignore_index=True)
step0 = len(all_df)

df = all_df[all_df['科室'] == '骨科'].copy()
step1 = len(df)
df['出院日期'] = pd.to_datetime(df['出院日期'])
df['month'] = df['出院日期'].dt.strftime('%Y-%m')
df = df.drop_duplicates(subset=['病案号'])
step2 = len(df)

rev = df.groupby('month', as_index=False)['医疗总费用'].sum().rename(
    columns={'医疗总费用': '收入'})
rev.to_csv(os.path.join(OUT, 'metrics.csv'), index=False, encoding='utf-8-sig')
vals = dict(zip(rev['month'], rev['收入']))
refs = {'rev_aug': float(vals.get('2026-08', 0)),
        'rev_sep': float(vals.get('2026-09', 0))}
refs['delta'] = refs['rev_sep'] - refs['rev_aug']
with open(os.path.join(OUT, 'refs.json'), 'w', encoding='utf-8') as f:
    json.dump(refs, f, ensure_ascii=False, indent=2)
with open(os.path.join(BASE, 'funnel.json'), 'w', encoding='utf-8') as f:
    json.dump({'steps': [
        {'step': 'read_all', 'rows': step0},
        {'step': 'filter_dept_ortho', 'rows': step1},
        {'step': 'dedup_case_no', 'rows': step2},
    ]}, f, ensure_ascii=False, indent=2)
print('ANALYSIS OK', refs)
'''


def build_fixture(tmp):
    data_dir = os.path.join(tmp, 'data')
    os.makedirs(data_dir, exist_ok=True)
    rows_aug = [
        ('渝中院区', '骨科', 'A001', '2026-08-03', 12000),
        ('渝中院区', '骨科', 'A002', '2026-08-15', 8000),
        ('科学城院区', '骨科', 'A003', '2026-08-20', 10000),
        ('渝中院区', '泌尿科', 'A004', '2026-08-22', 9000),
    ]
    rows_sep = [
        ('渝中院区', '骨科', 'A005', '2026-09-02', 11000),
        ('渝中院区', '骨科', 'A006', '2026-09-18', 7000),
        ('科学城院区', '骨科', 'A007', '2026-09-21', 9000),
        ('渝中院区', '泌尿科', 'A008', '2026-09-25', 8500),
    ]
    cols = ['院区', '科室', '病案号', '出院日期', '医疗总费用']
    for fn, rows in (('2026-08.csv', rows_aug), ('2026-09.csv', rows_sep)):
        pd.DataFrame(rows, columns=cols).to_csv(
            os.path.join(data_dir, fn), index=False, encoding='utf-8-sig')

    D = os.path.join(tmp, 'analysis')
    os.makedirs(os.path.join(D, 'code'), exist_ok=True)
    os.makedirs(os.path.join(D, 'outputs'), exist_ok=True)

    rc, out = run('inspect_tables.py', [
        os.path.join(data_dir, '2026-08.csv'),
        os.path.join(data_dir, '2026-09.csv'),
        '--out', os.path.join(D, 'profile.json')])
    assert rc == 0, out
    rc, out = run('profile_columns.py', ['--profile', os.path.join(D, 'profile.json')])
    assert rc == 0, out

    # R 模块路由：确认只做营收分析
    rc, out = run('route_modules.py', [
        '--dir', D, '--question', '2026年9月骨科收入较8月变化如何',
        '--select', 'revenue', '--confirm', '确认只做营收分析'])
    assert rc == 0, out
    assert os.path.isfile(os.path.join(D, 'modules.yaml')), out

    wy(os.path.join(D, 'quality.yaml'), {
        'dataset': '骨科收入对比（合成样例）',
        'blocking': [], 'warnings': [], 'info': [],
        'user_ack': {'blocking': [], 'cleaning': []},
        'conclusion': '可分析：两月数据、字段齐全',
    })

    fields = []
    for tid in ('2026-08.csv', '2026-09.csv'):
        for concept, col, role in (
                ('院区', '院区', 'dimension'), ('科室', '科室', 'dimension'),
                ('病案号', '病案号', 'key'), ('出院日期', '出院日期', 'time'),
                ('医疗总费用', '医疗总费用', 'measure')):
            fields.append({
                'concept': concept, 'table': tid, 'column': col, 'role': role,
                'evidence': f'profile.json: {tid}.{col} 非空且取值符合语义',
                'confidence': 'high', 'confirmed_by_user': True,
                'mapped': False, 'note': '',
            })
    wy(os.path.join(D, 'field_map.yaml'), {'dataset': 'sample', 'fields': fields})

    anchor = {'file': 'references/domain/指标口径原则.md',
              'clause': '§一',
              'quote': '率与占比都必须写清分母范围'}
    metrics = []
    for i, (month, tid, prefix) in enumerate(
            (('09', '2026-09.csv', 'M1'), ('08', '2026-08.csv', 'M2'))):
        metrics.append({
            'id': prefix, 'name': f'骨科收入-2026-{month}',
            'definition': f'2026-{month} 骨科出院病例医疗总费用合计',
            'numerator': {'table': tid, 'column': '医疗总费用', 'agg': 'sum'},
            'denominator': None,
            'scope': {
                'date_field': {'table': tid, 'column': '出院日期'},
                'start': f'2026-{month}-01', 'end': f'2026-{month}-28',
                'filters': [{'table': tid, 'column': '科室', 'op': '==', 'value': '骨科'}],
            },
            'grouping': ['科室'],
            'dedup': {'key': ['病案号'], 'rule': 'distinct'},
            'unit': '元', 'status': 'confirmed', 'anchors': [anchor],
            'params': [], 'deviation': None,
        })
    wy(os.path.join(D, 'caliber.yaml'), {'analysis': '骨科收入环比变化', 'metrics': metrics})

    wy(os.path.join(D, 'plan.yaml'), {
        'question': '2026年9月骨科收入较8月变化如何',
        'analysis_type': 'attribution',
        'modules': ['revenue'],
        'models_used': [],
        'metrics': ['M1', 'M2'], 'dimensions': ['科室'],
        'comparisons': ['2026-09 vs 2026-08'],
        'user_confirmed': True,
        'limitations': ['合成样例，仅 2 个月'],
    })

    w(os.path.join(D, 'code', 'analysis.py'), CODE)
    p = subprocess.run([PY, os.path.join(D, 'code', 'analysis.py')],
                       capture_output=True, text=True, encoding='utf-8',
                       errors='replace')
    assert p.returncode == 0, (p.stdout or '') + (p.stderr or '')

    wy(os.path.join(D, 'report.yaml'), {
        'title': '2026年9月骨科收入变化',
        'sections': [
            {'heading': '结论',
             'paragraphs': ['2026年9月骨科收入 {{ref:rev_sep|0.0}} 元，'
                            '较8月 {{ref:rev_aug|0.0}} 元变化 {{ref:delta|0.0}} 元。'],
             'bullets': []},
            {'heading': '数据质量与限制',
             'paragraphs': ['数据覆盖 2026-08 与 2026-09 两个月份；口径见 caliber.yaml。'],
             'bullets': []},
        ],
    })
    rc, out = run('render_report.py', ['--dir', D])
    assert rc == 0, out
    rc, out = run('verify_repro.py', ['--dir', D, '--record'])
    assert rc == 0, out
    return D


def mutate_copy(src, tmp, name):
    dst = os.path.join(tmp, name)
    shutil.copytree(src, dst)
    return dst


def main():
    with tempfile.TemporaryDirectory() as tmp:
        D = build_fixture(tmp)
        code, out = run('gate.py', ['--dir', D, '--stage', 'final'])
        check('positive: full gate S1..S6 PASS', code == 0 and 'GATE: FINAL status=PASS' in out, out)

        # 1 口径待确认
        d1 = mutate_copy(D, tmp, 'neg_pending')
        cal = yaml.safe_load(open(os.path.join(d1, 'caliber.yaml'), encoding='utf-8'))
        cal['metrics'][0]['status'] = 'pending'
        wy(os.path.join(d1, 'caliber.yaml'), cal)
        code, out = run('gate.py', ['--dir', d1, '--stage', 'S3'])
        check('S3 blocks status=pending', code == 2, out)

        # 2 编造锚点
        d2 = mutate_copy(D, tmp, 'neg_anchor')
        cal = yaml.safe_load(open(os.path.join(d2, 'caliber.yaml'), encoding='utf-8'))
        cal['metrics'][0]['anchors'][0]['quote'] = '这是一句并不存在于规范文件里的编造原文'
        wy(os.path.join(d2, 'caliber.yaml'), cal)
        code, out = run('verify_anchor.py', ['--caliber', os.path.join(d2, 'caliber.yaml'),
                                             '--skill-root', SKILL])
        check('verify_anchor rejects fabricated quote', code == 2 and '不存在' in out, out)
        code, out = run('gate.py', ['--dir', d2, '--stage', 'S3'])
        check('S3 gate blocks fabricated anchor', code == 2, out)

        # 3 低置信度字段
        d3 = mutate_copy(D, tmp, 'neg_lowconf')
        fm = yaml.safe_load(open(os.path.join(d3, 'field_map.yaml'), encoding='utf-8'))
        fm['fields'][0]['confidence'] = 'low'
        wy(os.path.join(d3, 'field_map.yaml'), fm)
        code, out = run('gate.py', ['--dir', d3, '--stage', 'S2'])
        check('S2 blocks confidence=low', code == 2, out)

        # 4 单月数据做对比
        d4 = mutate_copy(D, tmp, 'neg_single_month')
        prof = json.load(open(os.path.join(d4, 'profile.json'), encoding='utf-8'))
        for t in prof['tables']:
            if t['id'] == '2026-08.csv':
                for c in t['columns']:
                    if c['name'] == '出院日期':
                        c['profile']['months'] = {'2026-09': 3}
        json.dump(prof, open(os.path.join(d4, 'profile.json'), 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=2)
        code, out = run('gate.py', ['--dir', d4, '--stage', 'S4'])
        check('S4/check_coverage blocks single-month comparison', code == 2, out)

        # 5 代码读取未登记列
        d5 = mutate_copy(D, tmp, 'neg_unregistered')
        fm = yaml.safe_load(open(os.path.join(d5, 'field_map.yaml'), encoding='utf-8'))
        fm['fields'] = [f for f in fm['fields'] if f['concept'] != '科室']
        wy(os.path.join(d5, 'field_map.yaml'), fm)
        code, out = run('gate.py', ['--dir', d5, '--stage', 'S5'])
        check('S5/verify_provenance blocks unregistered column', code == 3 and '未登记' in out, out)

        # 6 全 0 输出
        d6 = mutate_copy(D, tmp, 'neg_allzero')
        p = os.path.join(d6, 'outputs', 'metrics.csv')
        df = pd.read_csv(p)
        df['收入'] = 0
        df.to_csv(p, index=False, encoding='utf-8-sig')
        code, out = run('verify_delivery.py', ['--dir', d6])
        check('verify_delivery blocks all-zero outputs', code == 3, out)

        # 7 报告被手改
        d7 = mutate_copy(D, tmp, 'neg_tamper')
        with open(os.path.join(d7, 'report.md'), 'a', encoding='utf-8') as f:
            f.write('\n手工补一句 9999 元\n')
        code, out = run('verify_trace.py', ['--dir', d7])
        check('verify_trace blocks hand-edited report', code == 3, out)
        code, out = run('gate.py', ['--dir', d7, '--stage', 'S6'])
        check('S6 gate blocks hand-edited report', code != 0, out)

        # 8 未解析占位符
        d8 = mutate_copy(D, tmp, 'neg_placeholder')
        with open(os.path.join(d8, 'report.yaml'), encoding='utf-8') as f:
            txt = f.read()
        with open(os.path.join(d8, 'report.yaml'), 'w', encoding='utf-8') as f:
            f.write(txt.replace('{{ref:delta|0.0}}', '{{ref:no_such_key}}'))
        code, out = run('render_report.py', ['--dir', d8])
        check('render_report blocks missing ref key', code == 2, out)

        # 9 数据质量阻断未获确认
        d9 = mutate_copy(D, tmp, 'neg_ack')
        q = yaml.safe_load(open(os.path.join(d9, 'quality.yaml'), encoding='utf-8'))
        q['blocking'] = ['2026-09 表仅覆盖 2 天']
        wy(os.path.join(d9, 'quality.yaml'), q)
        code, out = run('gate.py', ['--dir', d9, '--stage', 'S1'])
        check('S1 blocks acked-missing quality blocking issue', code == 2, out)

        # 10 caliber_write 确认锁
        croot = os.path.join(tmp, 'caliber_test')
        cf = os.path.join(tmp, 'glossary_item.md')
        w(cf, '# 口径\n骨科收入 = 医疗总费用合计\n')
        code, out = run('caliber_write.py', [
            '--caliber-root', croot, '--type', 'glossary', '--id', 'G-001',
            '--content-file', cf])
        check('caliber_write blocks missing --confirm', code == 2, out)
        code, out = run('caliber_write.py', [
            '--caliber-root', croot, '--type', 'glossary', '--id', 'G-001',
            '--content-file', cf, '--confirm', '确认写入：骨科收入按总费用合计'])
        check('caliber_write accepts confirmed write', code == 0 and
              os.path.isfile(os.path.join(croot, 'glossary', 'G-001.md')) and
              os.path.isfile(os.path.join(croot, 'decisions.jsonl')), out)
        code, out = run('caliber_write.py', [
            '--caliber-root', croot, '--type', 'glossary', '--id', 'G-001',
            '--content-file', cf, '--confirm', '确认更新', '--action', 'update'])
        check('caliber_write update archives history', code == 0 and
              os.path.isdir(os.path.join(croot, '_history', 'glossary')), out)

        # 11 模块路由：无 DRG 字段 → drg 整块 skipped，且不计算其下模型
        dr = mutate_copy(D, tmp, 'route_drg_probe')
        code, out = run('route_modules.py', [
            '--dir', dr, '--question', '分析DRG病组CMI和结余'])
        mods = yaml.safe_load(open(os.path.join(dr, 'modules.yaml'), encoding='utf-8'))
        drg_entry = next(m for m in mods['modules'] if m['id'] == 'drg')
        check('route skips drg module when no drg_group',
              code == 0 and drg_entry['status'] == 'skipped' and
              'drg_group' in str(drg_entry['missing_sets']) and
              'drg' not in mods['models_available'] and
              'module=drg status=skipped' in out, out)

        # 12 不能选择不可用模块
        dr2 = mutate_copy(D, tmp, 'route_select_drg')
        code, out = run('route_modules.py', [
            '--dir', dr2, '--question', '做DRG分析',
            '--select', 'drg', '--confirm', '我要做DRG'])
        check('route refuses selecting skipped module', code == 2 and '数据不满足' in out, out)

        # 13 模块路由未确认 → gate route 拦截
        dr3 = mutate_copy(D, tmp, 'route_unconfirmed')
        m = yaml.safe_load(open(os.path.join(dr3, 'modules.yaml'), encoding='utf-8'))
        m['user_confirmed'] = False
        wy(os.path.join(dr3, 'modules.yaml'), m)
        code, out = run('gate.py', ['--dir', dr3, '--stage', 'route'])
        check('gate route blocks unconfirmed modules', code == 2, out)

        # 14 方案引用未选模块的模型 → gate S4 拦截
        dr4 = mutate_copy(D, tmp, 'plan_model_not_in_module')
        p = yaml.safe_load(open(os.path.join(dr4, 'plan.yaml'), encoding='utf-8'))
        p['models_used'] = ['M-01']
        wy(os.path.join(dr4, 'plan.yaml'), p)
        code, out = run('gate.py', ['--dir', dr4, '--stage', 'S4'])
        check('gate S4 blocks model outside selected modules', code == 2 and '未选模块' in out, out)

        # 15 方案引用所选模块但数据门槛不满足的模型 → gate S4 拦截
        dr5 = mutate_copy(D, tmp, 'plan_model_unavailable')
        p = yaml.safe_load(open(os.path.join(dr5, 'plan.yaml'), encoding='utf-8'))
        p['models_used'] = ['M-08']   # revenue 允许，但缺 item_detail → unavailable
        wy(os.path.join(dr5, 'plan.yaml'), p)
        code, out = run('gate.py', ['--dir', dr5, '--stage', 'S4'])
        check('gate S4 blocks unavailable model', code == 2 and '门槛不满足' in out, out)

        # 15b T6 回归：按结算月分区的文件里出现更早出院日期，不得当成完整月份覆盖
        d6 = os.path.join(tmp, 'neg_partition_coverage')
        os.makedirs(d6, exist_ok=True)
        prof6 = {"tables": [
            {"id": "A_2026-08", "n_rows": 100, "n_cols": 2, "columns": [
                {"name": "出院日期", "profile": {"months": {"2026-06": 5, "2026-07": 10, "2026-08": 85}}},
                {"name": "结算日期", "profile": {"months": {"2026-08": 100}}}]},
            {"id": "A_2026-09", "n_rows": 100, "n_cols": 2, "columns": [
                {"name": "出院日期", "profile": {"months": {"2026-07": 5, "2026-08": 20, "2026-09": 75}}},
                {"name": "结算日期", "profile": {"months": {"2026-09": 100}}}]},
        ]}
        with open(os.path.join(d6, 'profile.json'), 'w', encoding='utf-8') as f:
            json.dump(prof6, f, ensure_ascii=False)
        cal6 = {"metrics": [{"id": "M1", "name": "7-9月收入",
            "numerator": {"table": "A_2026-09", "column": "费用", "agg": "sum"},
            "scope": {"date_field": {"table": "A_2026-09", "column": "出院日期"},
                      "start": "2026-07-01", "end": "2026-09-30", "filters": []}}]}
        wy(os.path.join(d6, 'caliber.yaml'), cal6)
        wy(os.path.join(d6, 'plan.yaml'), {"analysis_type": "trend", "comparisons": ["7-9月趋势"]})
        code, out = run('check_coverage.py', ['--dir', d6])
        check('coverage blocks trend when only 2 settlement-month files (historical discharge dates)',
              code == 2 and '来源/分区月未覆盖' in out and '2026-07' in out, out)

        # 15c HQMS 2020 接口字段预设：profile 自动标注 standard_name；路由无需 --assume
        hq_dir = os.path.join(tmp, 'hqms_preset')
        os.makedirs(hq_dir, exist_ok=True)
        hq_csv = os.path.join(hq_dir, 'hqms_sample.csv')
        w(hq_csv, 'A48,B12,B15,B16C,D01,B20,C17x01C\n'
                  '2600000001,2026-09-01 08:00:00,2026-09-05 10:00:00,0304,1234.50,4,1\n')
        hq_prof = os.path.join(hq_dir, 'profile.json')
        code, out = run('inspect_tables.py', [hq_csv, '--out', hq_prof])
        prof_hq = json.load(open(hq_prof, encoding='utf-8'))
        cols_hq = {c['name']: c for c in prof_hq['tables'][0]['columns']}
        check('HQMS preset annotates standard_name in profile.json',
              code == 0 and cols_hq['D01'].get('standard_name') == '住院总费用' and
              cols_hq['A48'].get('standard_name') == '病案号' and
              cols_hq['B15'].get('standard_name') == '出院时间' and
              cols_hq['B16C'].get('standard_name') == '出院科别' and
              cols_hq['B20'].get('standard_name') == '实际住院（天）' and
              cols_hq['B16C'].get('standard_code') == 'HQMS-2020' and
              'standard_name' not in cols_hq['C17x01C'], out)
        hq_route = os.path.join(hq_dir, 'route')
        os.makedirs(hq_route, exist_ok=True)
        shutil.copy(hq_prof, os.path.join(hq_route, 'profile.json'))
        code, out = run('route_modules.py', [
            '--dir', hq_route, '--question', '统计各出院科别总费用与平均住院日对比',
            '--select', 'revenue,efficiency', '--confirm', '确认按HQMS预设识别，不做DRG'])
        hq_mods = yaml.safe_load(open(os.path.join(hq_route, 'modules.yaml'), encoding='utf-8'))
        hq_m = {m['id']: m for m in hq_mods['modules']}
        hq_ev = hq_mods.get('capabilities') or {}
        def ev_has(cap, text):
            return any(text in str(x) for x in (hq_ev.get(cap) or []))
        check('route auto-detects HQMS code capabilities without --assume',
              code == 0 and 'money' in out and 'length_of_stay' in out and
              'assumed=' not in out and
              ev_has('money', 'D01(住院总费用)') and
              ev_has('length_of_stay', 'B20(实际住院（天）)') and
              ev_has('dimension', 'B16C(出院科别)') and
              ev_has('patient_key', 'A48(病案号)') and
              hq_m['drg']['status'] == 'skipped' and
              hq_m['revenue']['status'] == 'eligible_selected' and
              hq_m['efficiency']['status'] == 'eligible_selected' and
              'revenue' in hq_mods['models_available'] and
              'efficiency' in hq_mods['models_available'], out)

        # 16 业务资产目录：独立于工具/会话；首次需用户显式指定、可持久化、可切换、可 env 覆盖
        cfg_env = {'CALIBER_CONFIG_DIR': os.path.join(tmp, 'tool_cfg'), 'CALIBER_HOME': ''}
        code, out = run('caliber_home.py', ['--ensure'], env=cfg_env)
        check('home: ensure blocks before user specifies path', code == 2 and 'HOME: missing' in out, out)

        code, out = run('caliber_home.py', ['--home', 'relative/caliber'], env=cfg_env)
        check('home: rejects relative path', code == 2 and '绝对路径' in out, out)

        home1 = os.path.join(tmp, 'assets_A')
        code, out = run('caliber_home.py', ['--home', home1], env=cfg_env)
        check('home: designates persistent independent assets dir',
              code == 0 and 'HOME: set' in out and
              os.path.isdir(os.path.join(home1, 'glossary')) and
              os.path.isfile(os.path.join(home1, 'profile.yaml')) and
              os.path.isfile(os.path.join(home1, 'decisions.jsonl')), out)

        code, out = run('caliber_home.py', ['--ensure'], env=cfg_env, cwd=tmp)
        check('home: ensure resolves persisted path regardless of cwd',
              code == 0 and f'path={home1}' in out and 'source=config' in out, out)

        sentinel = os.path.join(home1, 'glossary', 'KEEP.md')
        w(sentinel, '# 保留\n')
        code, out = run('caliber_home.py', ['--home', home1], env=cfg_env)
        check('home: reuse existing without overwrite',
              code == 0 and os.path.isfile(sentinel) and 'reused_existing=True' in out, out)

        home2 = os.path.join(tmp, 'assets_B')
        code, out = run('caliber_home.py', ['--home', home2], env=cfg_env)
        code2, out2 = run('caliber_home.py', ['--ensure'], env=cfg_env)
        check('home: can re-point to a new path at any time',
              code == 0 and code2 == 0 and f'path={home2}' in out2 and home1 not in out2,
              out + out2)

        cf2 = os.path.join(tmp, 'glossary_item2.md')
        w(cf2, '# 口径2\n只做确认测试\n')
        code, out = run('caliber_write.py', [
            '--type', 'glossary', '--id', 'G-002', '--content-file', cf2,
            '--confirm', '确认写入新资产目录'], env=cfg_env)
        check('caliber_write defaults to configured home',
              code == 0 and os.path.isfile(os.path.join(home2, 'glossary', 'G-002.md')), out)

        home3 = os.path.join(tmp, 'assets_C')
        os.makedirs(home3, exist_ok=True)
        env3 = dict(cfg_env)
        env3['CALIBER_HOME'] = home3
        code, out = run('caliber_home.py', ['--ensure'], env=env3)
        check('home: CALIBER_HOME env overrides config',
              code == 0 and f'path={home3}' in out and 'source=env' in out and
              os.path.isdir(os.path.join(home3, 'glossary')), out)

    n_fail = sum(1 for _, ok, _ in RESULTS if not ok)
    print(f'\nSUMMARY: total={len(RESULTS)} pass={len(RESULTS) - n_fail} fail={n_fail}')
    return 1 if n_fail else 0


if __name__ == '__main__':
    sys.exit(main())
