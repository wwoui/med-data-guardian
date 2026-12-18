#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""业务资产目录解析（独立于 skill 安装目录 / agent 会话目录 / 具体工具软件）。

优先级：显式参数 > 环境变量 CALIBER_HOME > 用户级配置文件 default_home。
配置文件位置由操作系统用户配置目录决定（可用 CALIBER_CONFIG_DIR 覆盖）：
  - Windows: %APPDATA%/med-data-guardian/config.json
  - macOS:   ~/Library/Application Support/med-data-guardian/config.json
  - Linux:   $XDG_CONFIG_HOME 或 ~/.config/med-data-guardian/config.json
"""
import json
import os
import sys
from datetime import datetime

APP_NAME = 'med-data-guardian'
ENV_HOME = 'CALIBER_HOME'
ENV_CONFIG_DIR = 'CALIBER_CONFIG_DIR'
SKELETON_DIRS = ('glossary', 'field_maps', 'gotchas', 'analyses', '_history')


def config_dir():
    d = os.environ.get(ENV_CONFIG_DIR, '').strip()
    if d:
        return os.path.abspath(os.path.expanduser(d))
    home = os.path.expanduser('~')
    if os.name == 'nt':
        base = os.environ.get('APPDATA') or os.path.join(home, 'AppData', 'Roaming')
    elif sys.platform == 'darwin':
        base = os.path.join(home, 'Library', 'Application Support')
    else:
        base = os.environ.get('XDG_CONFIG_HOME') or os.path.join(home, '.config')
    return os.path.join(base, APP_NAME)


def config_path():
    return os.path.join(config_dir(), 'config.json')


def load_config():
    p = config_path()
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(cfg):
    d = config_dir()
    os.makedirs(d, exist_ok=True)
    p = config_path()
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return p


def resolve_home(explicit=None):
    """返回 (home_abs|None, source, error)。source: flag|env|config|none"""
    if explicit and str(explicit).strip():
        return os.path.abspath(os.path.expanduser(str(explicit).strip())), 'flag', ''
    env = os.environ.get(ENV_HOME, '').strip()
    if env:
        return os.path.abspath(os.path.expanduser(env)), 'env', ''
    cfg = load_config()
    h = str(cfg.get('default_home') or '').strip()
    if h:
        return os.path.abspath(os.path.expanduser(h)), 'config', ''
    return None, 'none', (
        '未配置业务资产目录（CALIBER_HOME 与 config.json 均无）；'
        f'请用户指定独立于工具/会话的绝对路径后运行 caliber_home.py --home "<路径>"')


def init_home(path):
    """初始化业务资产骨架；只补缺、不覆盖已有文件。返回 (path, created_list, existed_flag)。"""
    path = os.path.abspath(os.path.expanduser(path))
    existed = os.path.isdir(path) and any(
        os.path.exists(os.path.join(path, x)) for x in ('profile.yaml', 'glossary', 'analyses'))
    os.makedirs(path, exist_ok=True)
    created = []
    for d in SKELETON_DIRS:
        p = os.path.join(path, d)
        if not os.path.isdir(p):
            os.makedirs(p, exist_ok=True)
            created.append(d + '/')
    profile = os.path.join(path, 'profile.yaml')
    if not os.path.isfile(profile):
        with open(profile, 'w', encoding='utf-8') as f:
            f.write(
                '# 医数小卫士 · 本地画像（用户维护；与任何工具软件无关）\n'
                'role: ""\n'
                'language: zh-CN\n'
                'report_style: simple\n'
                'decimal_places: 1\n'
                'sensitive_fields: []\n'
                'thresholds: {}\n')
        created.append('profile.yaml')
    decisions = os.path.join(path, 'decisions.jsonl')
    if not os.path.isfile(decisions):
        open(decisions, 'a', encoding='utf-8').close()
        created.append('decisions.jsonl')
    readme = os.path.join(path, 'README.md')
    if not os.path.isfile(readme):
        with open(readme, 'w', encoding='utf-8') as f:
            f.write(
                '# 医数小卫士 · 业务资产目录\n\n'
                '本目录由用户指定，独立于任何 AI 工具/会话；迁移或备份只需复制本目录。\n\n'
                '## 目录\n\n'
                '- `profile.yaml`：角色、输出语言、小数位、阈值覆盖\n'
                '- `glossary/`：口径卡（经用户确认后才写入）\n'
                '- `field_maps/`：数据集字段映射\n'
                '- `gotchas/`：本组织特例与踩坑记录\n'
                '- `decisions.jsonl`：裁定台账（append-only）\n'
                '- `analyses/`：各次分析（模板/代码/产物/门禁日志）\n'
                '- `_history/`：旧版本归档\n\n'
                '## 原则\n\n'
                '- 只存约定与事实（口径/映射/坑/偏好），不存患者明细与原始数据。\n'
                '- 写入必须经用户确认（`caliber_write.py --confirm`）。\n'
                '- 切换或迁移：`python <SKILL>/scripts/caliber_home.py --home "<新绝对路径>"`。\n')
        created.append('README.md')
    gi = os.path.join(path, '.gitignore')
    if not os.path.isfile(gi):
        with open(gi, 'w', encoding='utf-8') as f:
            f.write('# 业务资产目录：可版本化口径/映射/规则；禁止提交原始患者数据与敏感产物\n')
        created.append('.gitignore')
    return path, created, existed
