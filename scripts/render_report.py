#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""报告渲染：把 report.yaml 里的 {{ref:key|fmt}} 替换成 outputs/refs.json 的值。

报告数字只能由本脚本注入，禁止手改 report.md：
  - report.yaml 的 title / sections[].heading / paragraphs / bullets 中可用占位符
  - outputs/refs.json 的 key 可由分析代码用计算结果写出（值为数字/字符串）
  - 占位符格式：{{ref:key}} 或 {{ref:key|fmt}}（fmt 为 Python format 规格）
任何未解析占位符 / 缺失 key / 格式错误 → 退出码 2。

用法: python render_report.py --dir <analysis_dir>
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


def load_refs(path):
    if not os.path.isfile(path):
        raise FileNotFoundError('outputs/refs.json 不存在')
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError('refs.json 必须是对象')
    return data


def render_text(text, refs, used):
    if text is None:
        return ''
    text = str(text)

    def sub(m):
        spec = m.group(1).strip()
        key, _, fmt = spec.partition('|')
        key, fmt = key.strip(), fmt.strip()
        if key not in refs:
            raise KeyError(f'缺少 ref: {key}')
        val = refs[key]
        if isinstance(val, dict) and 'value' in val:
            val = val['value']
        used.append(key)
        if fmt:
            try:
                return format(val, fmt)
            except Exception as e:
                raise ValueError(f"ref {key} 格式化失败: {e}")
        if isinstance(val, float):
            return f'{val:.6g}'
        return str(val)

    out = REF_RE.sub(sub, text)
    if '{{' in out:
        raise ValueError(f'存在未解析占位符: {out[:80]}')
    return out


def render(rep, refs):
    used = []
    lines = []
    title = render_text(rep.get('title', ''), refs, used)
    if title:
        lines.append(f'# {title}')
        lines.append('')
    for sec in rep.get('sections') or []:
        h = render_text(sec.get('heading', ''), refs, used)
        if h:
            lines.append(f'## {h}')
            lines.append('')
        for para in sec.get('paragraphs') or []:
            lines.append(render_text(para, refs, used))
            lines.append('')
        for b in sec.get('bullets') or []:
            lines.append('- ' + render_text(b, refs, used))
        if sec.get('bullets'):
            lines.append('')
    return '\n'.join(lines).rstrip() + '\n', used


def render_dir(d):
    rp = os.path.join(d, 'report.yaml')
    if not os.path.isfile(rp):
        raise FileNotFoundError('report.yaml 不存在')
    with open(rp, encoding='utf-8') as f:
        rep = yaml.safe_load(f) or {}
    refs = load_refs(os.path.join(d, 'outputs', 'refs.json'))
    md, used = render(rep, refs)
    with open(os.path.join(d, 'report.md'), 'w', encoding='utf-8') as f:
        f.write(md)
    return md, used


def main():
    ap = argparse.ArgumentParser(description='按 refs 渲染 report.md')
    ap.add_argument('--dir', required=True)
    a = ap.parse_args()
    try:
        md, used = render_dir(a.dir)
    except Exception as e:
        print(f'RENDER: FAIL {e}')
        return 2
    print(f'RENDER: ok refs_used={len(used)} bytes={len(md.encode("utf-8"))}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
