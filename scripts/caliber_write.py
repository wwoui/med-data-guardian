#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地知识写入锁：没有用户确认原话，不允许写业务资产目录。

用法:
  python caliber_write.py [--caliber-root <dir>] --type glossary|gotcha|field_map \
      --id <id> --content-file <file> --confirm "<用户确认原话>" [--action add|update]
  --caliber-root 省略时解析用户级业务资产目录（见 caliber_home.py；env CALIBER_HOME > config.json）。

行为：
  - --confirm 空白 → 退出 2（禁止静默沉淀）
  - update 时旧版本归档到 _history/<type>/<id>.<时间戳>.bak，再写新版本
  - glossary/gotcha 写为带 frontmatter 的 md；field_map 校验 YAML 合法后原样写入
  - 追加 decisions.jsonl（时间/类型/id/动作/确认原话/版本/sha256）
退出码: 0=成功, 2=参数/确认/内容/未配置资产目录
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime

import yaml

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import _caliber_home as ch

DIRS = {'glossary': ('glossary', '.md'), 'gotcha': ('gotchas', '.md'),
        'field_map': ('field_maps', '.yaml')}


def next_version(hist_dir, item_id):
    if not os.path.isdir(hist_dir):
        return 1
    return len([x for x in os.listdir(hist_dir) if x.startswith(item_id + '.v')]) + 1


def main():
    ap = argparse.ArgumentParser(description='本地知识确认写入')
    ap.add_argument('--caliber-root', default=None,
                    help='业务资产目录；省略则解析 CALIBER_HOME/config.json')
    ap.add_argument('--type', required=True, choices=['glossary', 'gotcha', 'field_map'])
    ap.add_argument('--id', required=True)
    ap.add_argument('--content-file', required=True)
    ap.add_argument('--confirm', default='')
    ap.add_argument('--action', default='add', choices=['add', 'update'])
    a = ap.parse_args()
    if not a.confirm or not a.confirm.strip():
        print('CALIBER: FAIL 缺少 --confirm（用户确认原话）；拒绝静默写入')
        return 2
    if not os.path.isfile(a.content_file):
        print(f'CALIBER: FAIL content-file 不存在: {a.content_file}')
        return 2
    sub, ext = DIRS[a.type]
    if a.caliber_root:
        root = os.path.abspath(a.caliber_root)
    else:
        home, source, err = ch.resolve_home()
        if not home:
            print('CALIBER: FAIL ' + err)
            print('HINT: 先运行 caliber_home.py --home "<绝对路径>" 指定业务资产目录')
            return 2
        root = home
    os.makedirs(os.path.join(root, sub), exist_ok=True)
    dest = os.path.join(root, sub, a.id + ext)
    if a.action == 'add' and os.path.exists(dest):
        print(f'CALIBER: FAIL {dest} 已存在；更新请用 --action update')
        return 2
    with open(a.content_file, encoding='utf-8') as f:
        content = f.read()
    if a.type == 'field_map':
        try:
            yaml.safe_load(content)
        except Exception as e:
            print(f'CALIBER: FAIL field_map 不是合法 YAML: {e}')
            return 2

    version = 1
    if a.action == 'update' and os.path.exists(dest):
        hist = os.path.join(root, '_history', a.type)
        os.makedirs(hist, exist_ok=True)
        ver = next_version(hist, a.id)  # 历史已有数 + 1 即旧版本号
        ts = datetime.now().strftime('%Y%m%d-%H%M%S')
        shutil.copy2(dest, os.path.join(hist, f'{a.id}.v{ver}.{ts}.bak'))
        version = ver + 1
    if a.type in ('glossary', 'gotcha'):
        if not content.lstrip().startswith('---'):
            fm = [
                '---',
                f'id: {a.id}',
                f'type: {a.type}',
                'status: active',
                f'version: {version}',
                f'updated_at: {datetime.now().isoformat(timespec="seconds")}',
                'source: user_confirmed',
                f'confirmed_quote: {json.dumps(a.confirm.strip(), ensure_ascii=False)}',
                '---',
                '',
            ]
            content = '\n'.join(fm) + content
    with open(dest, 'w', encoding='utf-8') as f:
        f.write(content)
    digest = hashlib.sha256(content.encode('utf-8')).hexdigest()
    rec = {
        'ts': datetime.now().isoformat(timespec='seconds'),
        'type': a.type, 'id': a.id, 'action': a.action, 'version': version,
        'confirm_quote': a.confirm.strip(), 'sha256': digest,
        'file': os.path.relpath(dest, root).replace('\\', '/'),
    }
    with open(os.path.join(root, 'decisions.jsonl'), 'a', encoding='utf-8') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    print(f'CALIBER: written type={a.type} id={a.id} action={a.action} version={version} file={rec["file"]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
