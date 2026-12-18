#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复现一致性锁：同一输入重跑，产物与报告必须逐字节一致（或明确改了什么）。

记录范围：outputs/** + report.md（若存在）的 sha256。
    python verify_repro.py --dir <analysis_dir> --record   # 出数后、final 前记录
    python verify_repro.py --dir <analysis_dir> --check    # 门禁比对
退出码: 0=PASS, 3=FAIL
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

LOCK = 'repro.lock.json'


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def snapshot(d):
    files = {}
    base = os.path.abspath(d)
    targets = []
    outdir = os.path.join(d, 'outputs')
    if os.path.isdir(outdir):
        for root, _, names in os.walk(outdir):
            for n in sorted(names):
                targets.append(os.path.join(root, n))
    rp = os.path.join(d, 'report.md')
    if os.path.isfile(rp):
        targets.append(rp)
    for fp in sorted(targets):
        rel = os.path.relpath(os.path.abspath(fp), base).replace('\\', '/')
        files[rel] = sha256(fp)
    return files


def main():
    ap = argparse.ArgumentParser(description='复现一致性记录/核对')
    ap.add_argument('--dir', required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--record', action='store_true')
    g.add_argument('--check', action='store_true')
    a = ap.parse_args()
    d = a.dir
    lockp = os.path.join(d, LOCK)
    cur = snapshot(d)
    if a.record:
        if not cur:
            print('REPRO: FAIL 没有可记录的文件（outputs/ 为空）')
            return 3
        with open(lockp, 'w', encoding='utf-8') as f:
            json.dump({'generated_at': datetime.now().isoformat(timespec='seconds'),
                       'files': cur}, f, ensure_ascii=False, indent=2)
        print(f'REPRO: recorded files={len(cur)}')
        return 0
    if not os.path.isfile(lockp):
        print('RESULT: FAIL')
        print('ISSUE: 缺少 repro.lock.json（先执行 --record）')
        return 3
    with open(lockp, encoding='utf-8') as f:
        lock = json.load(f)
    old = lock.get('files', {})
    issues = []
    for k in sorted(set(old) | set(cur)):
        if k not in cur:
            issues.append(f'文件消失: {k}')
        elif k not in old:
            issues.append(f'新增未记录文件: {k}')
        elif old[k] != cur[k]:
            issues.append(f'内容变化: {k}')
    print(f'REPRO: files={len(cur)} lock={len(old)}')
    for x in issues:
        print(f'ISSUE: {x}')
    print('RESULT: ' + ('FAIL' if issues else 'PASS'))
    return 3 if issues else 0


if __name__ == '__main__':
    sys.exit(main())
