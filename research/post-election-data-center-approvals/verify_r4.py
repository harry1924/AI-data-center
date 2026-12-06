"""Check event grain, source joins, export parity inputs and native chart references."""
from datetime import date
from statistics import median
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
weeks={r[0]:r for r in data['weekly'][1:]}
assert weeks['11-16'][1:10]==[2,2,1,None,1,2,1,8,9]
assert weeks['11-23'][1:10]==[None,None,None,1,None,None,1,1,2]
assert all(x is None for x in weeks['11-30'][1:12])
assert sum(r[10] or 0 for r in weeks.values())==7
all_d={r[1]:r for r in data['duration'][1:]}
assert all_d['185685'][4]==45 and all_d['185685'][11]=='关联候选'
assert '两台512hp' in all_d['185498'][14]
assert median(r[4] for r in all_d.values() if r[6] in ('后案卷','后交叉'))==89
assert median(r[4] for r in all_d.values() if r[6] in ('后案卷','后交叉','后计算','后候选'))==77
assert all(row[16] and row[-2]=='2026-12-06' for row in data['cohort'][1:])
pa=r4.prior.read('pa_decisions',r4.DATA)
assert (date.fromisoformat(pa[0]['签发日'])-date.fromisoformat(pa[0]['收件日'])).days==211
assert pa[0]['事件ID']=='E46' and pa[0]['Auth ID']=='1565874' and pa[0]['PF']=='883491'
assert pa[1]['签发日']=='2026-10-26' and not pa[1]['历时日']
assert any(x['事件ID']=='E46' for x in r4.prior.read('事件',r4.prior.BASE/'data'))
assert {'S114','S115','S116'}<={x['来源ID'] for x in r4.prior.read('source_index')}
assert all(not r['精确恢复日'] for r in r4.prior.read('water_states'))
assert len(r4.prior.read('pa_tracker_permits')) == 75

file = r4.prior.OUT / f'{r4.prior.STEM}_{r4.VERSION}.xlsx'
wb = load_workbook(file)
assert all(s.sheet_view.zoomScale==100 and s.sheet_view.showGridLines is False for s in wb)
assert wb['得州周度已核决定']['B12'].data_type == 'e'
assert len([c for s in wb for c in s._charts]) == 6
assert wb.sheetnames[1:4]==['得州周度已核决定','得州许可耗时','得州固定组已核结局']
assert any(row[0]=='E46' for row in wb['事件'].values)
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
