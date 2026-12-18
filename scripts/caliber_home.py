#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""业务资产目录（<HOME>）入口：首次激活由用户指定，随时可重新指定；独立于工具/会话。

用法:
  python caliber_home.py --ensure
      解析可用目录（CALIBER_HOME 环境变量 > 用户级 config.json）。
      未配置 → 退出码 2 并提示；此时必须询问用户指定绝对路径后执行 --home。
  python caliber_home.py --home "<绝对路径>"
      指定/切换业务资产目录并持久化（初始化骨架，不覆盖已有文件）；相对路径拒绝。
  python caliber_home.py --show [--json]
      查看当前解析结果（未配置也返回 0）。
  python caliber_home.py --unset
      移除配置中的 default_home（不影响目录内已有数据）。

输出固定行：
  HOME: ok path=<abs> source=config|env|flag
  HOME: set path=<abs> created=<...>
  HOME: missing ... / HOME: missing_dir path=<...>
退出码: 0=成功, 2=未配置/路径非法
"""
import argparse
import json
import os
import sys
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import _caliber_home as ch

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass


def emit(a, result):
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for line in result.get('_lines', []):
            print(line)


def main():
    ap = argparse.ArgumentParser(description='业务资产目录解析/指定（独立于工具软件）')
    ap.add_argument('--home', default=None, help='指定/切换业务资产目录（必须绝对路径，持久化）')
    ap.add_argument('--set-home', dest='home_alias', default=None, help='同 --home')
    ap.add_argument('--ensure', action='store_true', help='解析并确认目录可用（未配置退出 2）')
    ap.add_argument('--show', action='store_true', help='显示当前配置与解析结果')
    ap.add_argument('--unset', action='store_true', help='移除配置中的 default_home')
    ap.add_argument('--json', action='store_true', help='JSON 输出')
    a = ap.parse_args()

    new_home = a.home if a.home is not None else a.home_alias

    if a.unset:
        cfg = ch.load_config()
        cfg.pop('default_home', None)
        cfg['updated_at'] = datetime.now().isoformat(timespec='seconds')
        ch.save_config(cfg)
        res = {'status': 'unset', 'config_path': ch.config_path(), '_lines': ['HOME: unset']}
        emit(a, res)
        return 0

    if new_home is not None:
        raw = str(new_home).strip()
        if not raw:
            emit(a, {'status': 'fail', '_lines': ['HOME: FAIL --home 不能为空']})
            return 2
        expanded = os.path.expanduser(raw)
        if not os.path.isabs(expanded):
            emit(a, {'status': 'fail',
                     '_lines': ['HOME: FAIL 必须指定绝对路径（不能相对当前会话/工作目录）: ' + raw]})
            return 2
        path = os.path.abspath(expanded)
        try:
            path, created, existed = ch.init_home(path)
        except Exception as e:
            emit(a, {'status': 'fail', '_lines': [f'HOME: FAIL 初始化失败: {e}']})
            return 2
        cfg = ch.load_config()
        cfg['default_home'] = path
        cfg['updated_at'] = datetime.now().isoformat(timespec='seconds')
        ch.save_config(cfg)
        lines = [f"HOME: set path={path} created={','.join(created) or '-'} "
                 f"reused_existing={existed} config={ch.config_path()}"]
        env_set = os.environ.get(ch.ENV_HOME, '').strip()
        if env_set:
            eff = os.path.abspath(os.path.expanduser(env_set))
            lines.append(f"HOME: NOTE 环境变量 {ch.ENV_HOME}={eff} 优先于配置；如需用刚设置的路径请取消该环境变量")
        res = {'status': 'set', 'home': path, 'created': created,
               'reused_existing': existed, 'config_path': ch.config_path(), '_lines': lines}
        emit(a, res)
        return 0

    home, source, err = ch.resolve_home()
    if not home:
        lines = ['HOME: missing', 'HINT: 请询问用户指定一个独立于工具/会话的绝对路径，然后运行 '
                 'caliber_home.py --home "<绝对路径>"']
        if a.json:
            emit(a, {'status': 'missing', 'hint': err, '_lines': lines})
        else:
            print(lines[0])
            print('HINT: ' + err)
        return 0 if a.show else 2

    if not os.path.isdir(home):
        lines = [f'HOME: missing_dir path={home} source={source}',
                 'HINT: 目录不存在；请确认路径或用 --home "<绝对路径>" 重新指定/创建']
        if a.json:
            emit(a, {'status': 'missing_dir', 'home': home, 'source': source, '_lines': lines})
        else:
            for ln in lines:
                print(ln)
        return 0 if a.show else 2

    try:
        path, created, existed = ch.init_home(home)
    except Exception as e:
        print(f'HOME: FAIL 初始化骨架失败: {e}')
        return 2
    lines = [f'HOME: ok path={path} source={source} '
             f'created={",".join(created) or "-"} reused_existing={existed}']
    if source == 'env':
        cfg_home = ch.load_config().get('default_home')
        if cfg_home and os.path.abspath(os.path.expanduser(cfg_home)) != path:
            lines.append(f'HOME: NOTE 生效为环境变量 {ch.ENV_HOME}；配置默认路径为 {cfg_home}')
    res = {'status': 'ok', 'home': path, 'source': source, 'created': created,
           'reused_existing': existed, 'config_path': ch.config_path(), '_lines': lines}
    emit(a, res)
    return 0


if __name__ == '__main__':
    sys.exit(main())
