#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""原文锚定校验：口径卡的 anchors 必须能落到真实原文片段。

规则（每个 metric 至少 1 条 anchor）：
  - file 以 references/ 开头或相对路径：在 skill_root / analysis_dir 下能找到文件；
    quote 去空白归一后必须是该文件正文的真实子串（防编造原文）。
  - file == "user"：视为用户口述口径，要求 confirmed_by_user: true，quote 非空。
  - quote 长度 ≤ 60 字符（模板建议 ≤ 50）。

用法:
  python verify_anchor.py --caliber <caliber.yaml> [--skill-root <dir>] [--analysis-dir <dir>]
输出:
  ANCHOR: metrics=n anchors=m user=n
  ISSUE: ...
  RESULT: PASS | FAIL
退出码: 0=PASS, 2=FAIL/参数错误
"""
import argparse
import os
import re
import sys

import yaml

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

MAX_QUOTE = 60


def norm(s):
    return re.sub(r'\s+', ' ', str(s)).strip()


def check_caliber(caliber, skill_root, analysis_dir=None):
    issues = []
    n_metrics = 0
    n_anchors = 0
    n_user = 0
    metrics = (caliber or {}).get('metrics') or []
    if not metrics:
        return ['caliber.yaml 没有 metrics'], 0, 0, 0
    file_cache = {}
    for m in metrics:
        n_metrics += 1
        mid = m.get('id', '?')
        anchors = m.get('anchors') or []
        if not anchors:
            issues.append(f"[{mid}] 缺少 anchors（至少 1 条原文锚点或 user 确认）")
            continue
        for i, a in enumerate(anchors):
            n_anchors += 1
            tag = f"[{mid}].anchors[{i}]"
            file = str(a.get('file', '')).strip()
            quote = str(a.get('quote', '')).strip()
            if not quote:
                issues.append(f"{tag} quote 为空")
                continue
            if len(quote) > MAX_QUOTE:
                issues.append(f"{tag} quote 过长({len(quote)}>{MAX_QUOTE})")
            if file in ('user', 'user_statement'):
                n_user += 1
                if a.get('confirmed_by_user') is not True:
                    issues.append(f"{tag} 用户口径须 confirmed_by_user: true")
                continue
            if not file:
                issues.append(f"{tag} 缺少 file")
                continue
            candidates = []
            if os.path.isabs(file):
                candidates.append(file)
            else:
                if skill_root:
                    candidates.append(os.path.join(skill_root, file))
                if analysis_dir:
                    candidates.append(os.path.join(analysis_dir, file))
                candidates.append(file)
            found = next((c for c in candidates if os.path.isfile(c)), None)
            if not found:
                issues.append(f"{tag} 锚点文件不存在: {file}")
                continue
            if found not in file_cache:
                try:
                    with open(found, encoding='utf-8') as f:
                        file_cache[found] = norm(f.read())
                except Exception as e:
                    issues.append(f"{tag} 读取锚点文件失败: {e}")
                    continue
            if norm(quote) not in file_cache[found]:
                issues.append(f"{tag} 引文在文件中不存在（疑似编造/改写）: {quote[:30]}…")
    return issues, n_metrics, n_anchors, n_user


def main():
    ap = argparse.ArgumentParser(description='校验口径卡原文锚点')
    ap.add_argument('--caliber', required=True)
    ap.add_argument('--skill-root', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument('--analysis-dir', default=None)
    a = ap.parse_args()
    if not os.path.isfile(a.caliber):
        print(f"RESULT: FAIL (caliber not found: {a.caliber})")
        return 2
    with open(a.caliber, encoding='utf-8') as f:
        caliber = yaml.safe_load(f) or {}
    issues, nm, na, nu = check_caliber(caliber, a.skill_root, a.analysis_dir)
    print(f"ANCHOR: metrics={nm} anchors={na} user={nu}")
    for x in issues:
        print(f"ISSUE: {x}")
    print('RESULT: ' + ('FAIL' if issues else 'PASS'))
    return 2 if issues else 0


if __name__ == '__main__':
    sys.exit(main())
