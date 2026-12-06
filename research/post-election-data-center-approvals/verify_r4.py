"""Check event grain, source joins, export parity inputs and native chart references."""
from pathlib import Path
from zipfile import ZipFile
import re
from xml.etree import ElementTree as ET

from openpyxl import load_workbook

import build_r4 as r4

data = r4.tables()
for name, table in data.items():
    assert (r4.DATA / f'{name}.csv').read_text(encoding='utf-8-sig').splitlines() == r4.prior.csv_text(table).splitlines(), name
assert len(data['cohort']) == 22
assert len({row[1] for row in data['cohort'][1:]}) == 21
assert data['clearance'][-1] == ['2026-12-06', 3, 2, 16]
assert [r[5] for r in data['weekly'] if r[0] in ('11-16','11-23','11-30')] == [9,2,None]
assert sorted(r[4] for r in data['duration'][1:] if r[6]=='后标准') == [45,63,69,85,93,106]
assert all(not r['精确恢复日'] for r in r4.prior.read('water_states'))
assert len(r4.prior.read('pa_tracker_permits')) == 75

file = r4.prior.OUT / f'{r4.prior.STEM}_R4.xlsx'
wb = load_workbook(file)
assert all(s.sheet_view.zoomScale==100 and s.sheet_view.showGridLines is False for s in wb)
assert wb['得州周度已核决定']['B12'].data_type == 'e'
assert len([c for s in wb for c in s._charts]) == 6
ns = {'c':'http://schemas.openxmlformats.org/drawingml/2006/chart',
      'a':'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing'}
with ZipFile(file) as z:
    for name in [n for n in z.namelist() if re.fullmatch(r'xl/charts/chart\d+.xml',n)]:
        tree = ET.fromstring(z.read(name))
        formulas = [v.text for v in tree.findall('.//c:f',ns)]
        targets = {f.split('!')[0].strip("'") for f in formulas}
        assert len(targets)==1 and targets.pop() in wb.sheetnames, (name,formulas)
        assert all(e.get('val')=='out' for e in tree.findall('.//c:majorTickMark',ns)),name
    for name in [n for n in z.namelist() if re.fullmatch(r'xl/drawings/drawing\d+.xml',n)]:
        ext=ET.fromstring(z.read(name)).find('.//a:ext',ns)
        assert ext.attrib == {'cx':'4320000','cy':'2880000'},(name,ext.attrib)
print('21 fixed cases, 3 known approvals/registrations, 2 known closures, 16 unknown; six native charts, same-sheet ranges, #N/A and 12×8 cm.')
