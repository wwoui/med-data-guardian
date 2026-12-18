# -*- coding: utf-8 -*-
"""
XLSX 语义自检（与生成器异构：zipfile + ElementTree，不用 openpyxl）。

用途：发现「XML 语法合法但语义非法」的隐蔽缺陷，典型如
      '= 费率 …' 被 write() 当成公式写成 <f>…</f>，Excel 拒绝打开。

用法：
    python verify_xlsx_semantics.py <文件.xlsx>                  # 默认：只报可疑公式
    python verify_xlsx_semantics.py <文件.xlsx> --expect-no-formulas   # 纯填报表：任何公式即失败

检查项：
    1. 所有 xl/worksheets/*.xml 可被 ElementTree 解析
    2. 公式单元格：--expect-no-formulas 下计数必须为 0；默认下报可疑公式
       可疑 = 公式体含 CJK 且不在引号内，或含 xlsx 非法运算符（× ÷ ± 等）
    3. mergeCell 引用不越界（不超过 dimension）
    4. dimension 与实际出现的最大行/列一致

输出（固定行，便于回传）：
    SEMANTIC: file=… sheets=n formulas=m suspicious=k
    ISSUE: …
    RESULT: PASS | FAIL
退出码：0=PASS，1=FAIL，2=参数错误
"""
import os
import re
import sys
import io
import zipfile
from xml.etree import ElementTree as ET

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
CJK = re.compile(r'[\u4e00-\u9fff\u3400-\u4dbf]')
BAD_OPS = re.compile(r'[×÷±≠≤≥∞√]')


def col_num(ref):
    n = 0
    for ch in ref:
        if ch.isalpha():
            n = n * 26 + ord(ch.upper()) - 64
        else:
            break
    return n


def cell_rc(ref):
    m = re.match(r'([A-Z]+)(\d+)', ref or '')
    if not m:
        return None, None
    return int(m.group(2)), col_num(m.group(1))


def formula_is_suspicious(body):
    """合法 Excel 公式的函数名/引用都是 ASCII；中文只在字符串常量里（引号内）。"""
    if not body:
        return True
    if BAD_OPS.search(body):
        return True
    cleaned = re.sub(r'"[^"]*"', '', body)  # 去掉引号内字符串
    return bool(CJK.search(cleaned))


def main():
    args = [a for a in sys.argv[1:] if a != '--expect-no-formulas']
    strict = '--expect-no-formulas' in sys.argv
    if len(args) != 1 or not os.path.isfile(args[0]):
        print('用法: python verify_xlsx_semantics.py <文件.xlsx> [--expect-no-formulas]', file=sys.stderr)
        return 2
    path = args[0]

    issues = []
    n_sheets = n_formulas = n_suspicious = 0

    try:
        z = zipfile.ZipFile(path)
    except Exception as e:
        print('RESULT:  FAIL (无法打开 zip: %s)' % e)
        return 1

    sheet_parts = sorted(n for n in z.namelist() if re.fullmatch(r'xl/worksheets/sheet\d+\.xml', n))
    for part in sheet_parts:
        n_sheets += 1
        raw = z.read(part)
        try:
            root = ET.fromstring(raw)
        except Exception as e:
            issues.append('%s: XML 解析失败 %s' % (part, e))
            continue

        # dimension
        dim = root.find('{%s}dimension' % NS)
        dim_max_r = dim_max_c = 0
        if dim is not None and dim.get('ref'):
            m = re.match(r'[A-Z]+\d+:([A-Z]+)(\d+)', dim.get('ref'))
            if m:
                dim_max_r, dim_max_c = int(m.group(2)), col_num(m.group(1))

        # cells / formulas
        max_r = max_c = 0
        for c in root.iter('{%s}c' % NS):
            r, col = cell_rc(c.get('r'))
            if r:
                max_r = max(max_r, r)
                max_c = max(max_c, col)
            f = c.find('{%s}f' % NS)
            if f is not None:
                n_formulas += 1
                body = f.text or ''
                if strict or formula_is_suspicious(body):
                    n_suspicious += 1
                    issues.append('%s!%s: 公式体=%r%s' % (
                        part.split('/')[-1], c.get('r'), body[:80],
                        '（--expect-no-formulas 禁止任何公式）' if strict else '（可疑）'))

        if dim is not None and (dim_max_r or dim_max_c):
            if (max_r, max_c) != (dim_max_r, dim_max_c):
                issues.append('%s: dimension 声明 %d行×%d列，实有 %d行×%d列' % (
                    part.split('/')[-1], dim_max_r, dim_max_c, max_r, max_c))

        # mergeCells 越界
        for mc in root.iter('{%s}mergeCell' % NS):
            ref = mc.get('ref') or ''
            if ':' not in ref:
                issues.append('%s: 非法 mergeCell ref=%r' % (part.split('/')[-1], ref))
                continue
            a, b = ref.split(':', 1)
            r1, c1 = cell_rc(a)
            r2, c2 = cell_rc(b)
            if None in (r1, c1, r2, c2):
                issues.append('%s: 无法解析 mergeCell ref=%r' % (part.split('/')[-1], ref))
            elif dim_max_r and (max(r1, r2) > dim_max_r or max(c1, c2) > dim_max_c):
                issues.append('%s: mergeCell %s 越界（dimension %d×%d）' % (
                    part.split('/')[-1], ref, dim_max_r, dim_max_c))

    z.close()

    if n_sheets == 0:
        issues.append('未找到任何 xl/worksheets/sheet*.xml')

    print('SEMANTIC: file=%s sheets=%d formulas=%d suspicious=%d' % (
        os.path.basename(path), n_sheets, n_formulas, n_suspicious))
    for it in issues[:50]:
        print('ISSUE: ' + it)
    if len(issues) > 50:
        print('ISSUE: ... 其余 %d 条省略' % (len(issues) - 50))

    ok = not issues and not (strict and n_formulas)
    print('RESULT:  %s' % ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:
        print('RESULT:  FAIL (脚本异常: %s)' % e)
        sys.exit(1)
