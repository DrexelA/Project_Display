#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重建 AMCL 实验数据表：CSV + XLSX，并核验实际数据行数。

数据源：归档副本（与当前文件已交叉验证字节一致）。
流程：备份 -> 从源重新解析 -> 重新导出 CSV/XLSX -> 重新打开核验行数。
只用标准库（csv / zipfile / xml），不依赖 openpyxl。
"""

import csv
import os
import re
import shutil
import zipfile
from xml.etree import ElementTree as ET

BASE = '/home/drexel/essay_realization'
TMP = os.path.join(BASE, '.tmp')
ARCH = os.path.join(BASE, '归档', '20261206-容错实验参数化')
BACKUP = os.path.join(BASE, '归档', '20261206-表格重建备份')

DATASETS = [
    {
        'name': 'amcl_tolerance',
        'src': os.path.join(ARCH, 'amcl_tolerance.csv'),
        'csv_out': os.path.join(TMP, 'amcl_tolerance.csv'),
        'xlsx_out': os.path.join(TMP, 'amcl_tolerance.xlsx'),
        'sheet': 'tolerance',
    },
    {
        'name': 'amcl_repeat',
        'src': os.path.join(ARCH, 'amcl_repeat.csv'),
        'csv_out': os.path.join(TMP, 'amcl_repeat.csv'),
        'xlsx_out': os.path.join(TMP, 'amcl_repeat.xlsx'),
        'sheet': 'repeat',
    },
]


def xml_escape(s):
    return (s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
             .replace('"', '&quot;'))


def col_letter(idx):
    """0 -> A, 1 -> B, ... 25 -> Z, 26 -> AA"""
    letters = ''
    idx += 1
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def write_minimal_xlsx(path, sheet_name, rows):
    """用标准库 zipfile 写一个 Excel 可打开的最小合法 xlsx。"""
    # 数字型单元格用 t="n"，其余 inline string
    def is_number(s):
        try:
            float(s)
            return True
        except ValueError:
            return False

    row_xml = []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, val in enumerate(row):
            ref = f'{col_letter(c)}{r}'
            if is_number(val):
                cells.append(f'<c r="{ref}"><v>{val}</v></c>')
            else:
                cells.append(
                    f'<c r="{ref}" t="inlineStr"><is><t>{xml_escape(val)}</t></is></c>')
        row_xml.append(f'<row r="{r}">' + ''.join(cells) + '</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData>' + ''.join(row_xml) + '</sheetData></worksheet>')

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>')

    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>')

    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{xml_escape(sheet_name)}" sheetId="1" r:id="rId1"/></sheets>'
        '</workbook>')

    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>')

    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', content_types)
        z.writestr('_rels/.rels', rels)
        z.writestr('xl/workbook.xml', workbook)
        z.writestr('xl/_rels/workbook.xml.rels', wb_rels)
        z.writestr('xl/worksheets/sheet1.xml', sheet_xml)


def verify_xlsx(path):
    """重新打开 xlsx，解析 sheet1.xml 数实际数据行数。"""
    with zipfile.ZipFile(path, 'r') as z:
        names = z.namelist()
        assert 'xl/worksheets/sheet1.xml' in names, f'缺少 sheet1.xml: {names}'
        xml_bytes = z.read('xl/worksheets/sheet1.xml')
    root = ET.fromstring(xml_bytes)
    ns = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    rows = root.findall(f'{ns}sheetData/{ns}row')
    return len(rows), len(xml_bytes)


def verify_csv(path):
    """重新打开 csv，返回（总行数, 数据行数, 表头）。"""
    with open(path, 'r', encoding='utf-8', newline='') as f:
        rows = list(csv.reader(f))
    if not rows:
        return 0, 0, []
    return len(rows), len(rows) - 1, rows[0]


def main():
    os.makedirs(BACKUP, exist_ok=True)

    for ds in DATASETS:
        name = ds['name']
        print(f'===== {name} =====')

        # 1) 源数据必须非空
        assert os.path.exists(ds['src']), f'源文件缺失: {ds["src"]}'
        with open(ds['src'], 'r', encoding='utf-8', newline='') as f:
            src_rows = list(csv.reader(f))
        assert len(src_rows) >= 2, f'源数据为空或只有表头: {ds["src"]}'
        print(f'源数据（归档）: {len(src_rows) - 1} 行数据 + 1 行表头')

        # 2) 备份当前文件，禁止覆盖式写入
        if os.path.exists(ds['csv_out']):
            dst = os.path.join(BACKUP, f'{name}.csv')
            shutil.copy2(ds['csv_out'], dst)
            print(f'已备份当前文件 -> {dst}')

        # 3) 重新生成 CSV（RFC 4180，\r\n 行尾）
        with open(ds['csv_out'], 'w', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            w.writerows(src_rows)
        print(f'CSV 已重建 -> {ds["csv_out"]}')

        # 4) 重新生成 XLSX
        write_minimal_xlsx(ds['xlsx_out'], ds['sheet'], src_rows)
        print(f'XLSX 已重建 -> {ds["xlsx_out"]}')

        # 5) 重新打开核验
        total, data, header = verify_csv(ds['csv_out'])
        print(f'CSV 复核: 总 {total} 行, 数据 {data} 行, 表头 {header}')
        assert data == len(src_rows) - 1, 'CSV 行数与源不一致'
        assert data > 0, 'CSV 数据 0 行，不允许报告成功'

        xrows, xbytes = verify_xlsx(ds['xlsx_out'])
        print(f'XLSX 复核: sheet 实际 {xrows} 行（含表头）, XML {xbytes} 字节')
        assert xrows == len(src_rows), 'XLSX 行数与源不一致'
        assert xrows > 1, 'XLSX 数据 0 行，不允许报告成功'

        # 6) 数值抽样校验：第一列偏移量序列必须与源一致
        with open(ds['csv_out'], 'r', encoding='utf-8', newline='') as f:
            check = list(csv.reader(f))
        assert [r[0] for r in check[1:]] == [r[0] for r in src_rows[1:]], '首列不一致'
        print(f'首列抽样一致: {[r[0] for r in check[1:]]}')
        print()

    print('全部重建并通过核验。')


if __name__ == '__main__':
    main()
