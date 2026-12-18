#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""报告留痕核对：report.md 必须等于 report.yaml + outputs/refs.json 的渲染结果。

防：手改数字、口算改数、占位符残留、报告与产物两张皮。
用法: python verify_trace.py --dir <analysis_dir>
输出: TRACE: refs=n used=m / ISSUE / RESULT
退出码: 0=PASS, 3=FAIL
"""
import argparse
import json
import os
import re
import sys

import yaml

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

REF_RE = re.compile(r'\{\{ref:([^{}]+?)\}\}')


def render_text(text, refs, used):
    text = '' if text is None else str(text)

    def sub(m):
        key, _, fmt = m.group(1).strip().partition('|')
        key, fmt = key.strip(), fmt.strip()
        if key not in refs:
            raise KeyError(f'缺少 ref: {key}')
        val = refs[key]
        if isinstance(val, dict) and 'value' in val:
            val = val['value']
        used.append(key)
        if fmt:
            return format(val, fmt)
        return f'{val:.6g}' if isinstance(val, float) else str(val)

    out = REF_RE.sub(sub, text)
    if '{{' in out:
        raise ValueError('未解析占位符')
    return out


def expected_md(rep, refs):
    used = []
    lines = []
    title = render_text(rep.get('title', ''), refs, used)
    if title:
        lines += [f'# {title}', '']
    for sec in rep.get('sections') or []:
        h = render_text(sec.get('heading', ''), refs, used)
        if h:
            lines += [f'## {h}', '']
        for para in sec.get('paragraphs') or []:
            lines += [render_text(para, refs, used), '']
        for b in sec.get('bullets') or []:
            lines.append('- ' + render_text(b, refs, used))
        if sec.get('bullets'):
            lines.append('')
    return ('\n'.join(lines).rstrip() + '\n'), used


def main():
    ap = argparse.ArgumentParser(description='校验报告与口径/产物一致')
    ap.add_argument('--dir', required=True)
    a = ap.parse_args()
    d = a.dir
    issues = []
    rp = os.path.join(d, 'report.yaml')
    mp = os.path.join(d, 'report.md')
    refp = os.path.join(d, 'outputs', 'refs.json')
    for fp, name in ((rp, 'report.yaml'), (mp, 'report.md'), (refp, 'outputs/refs.json')):
        if not os.path.isfile(fp):
            issues.append(f'缺少 {name}')
    if issues:
        print('TRACE: FAIL')
        for x in issues:
            print(f'ISSUE: {x}')
        print('RESULT: FAIL')
        return 3
    with open(rp, encoding='utf-8') as f:
        rep = yaml.safe_load(f) or {}
    with open(refp, encoding='utf-8') as f:
        refs = json.load(f)
    with open(mp, encoding='utf-8') as f:
        actual = f.read()
    if '{{' in actual:
        issues.append('report.md 存在未解析占位符 {{...}}')
    try:
        want, used = expected_md(rep, refs)
    except Exception as e:
        issues.append(f'渲染预期失败: {e}')
        want, used = '', []
    if want and actual.strip() != want.strip():
        issues.append('report.md 与 report.yaml+refs.json 渲染结果不一致（疑似手改数字或未重新渲染）')
    if not used:
        issues.append('报告中没有任何 {{ref:...}} 数值引用（数字必须来自产物）')
    print(f'TRACE: refs={len(refs)} used={len(set(used))}')
    for x in issues:
        print(f'ISSUE: {x}')
    print('RESULT: ' + ('FAIL' if issues else 'PASS'))
    return 3 if issues else 0


if __name__ == '__main__':
    sys.exit(main())
