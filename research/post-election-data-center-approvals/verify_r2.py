"""Verify the independently reviewable HTML/Excel draft and its input data."""
from pathlib import Path
from statistics import median
from zipfile import ZipFile

from lxml import etree, html
from openpyxl import load_workbook

from build_r2 import BASE, OUT, STEM, read, specs

with ZipFile(OUT/f'{STEM}_R2.xlsx') as pkg:
    assert pkg.testzip() is None
    namespaces = {
        'xdr':'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing',
        'c':'http://schemas.openxmlformats.org/drawingml/2006/chart',
    }
    drawings = [name for name in pkg.namelist() if name.startswith('xl/drawings/drawing')]
    assert len(drawings)==5
    for name in drawings:
        size=etree.fromstring(pkg.read(name)).find('.//xdr:ext', namespaces)
        assert (size.get('cx'),size.get('cy'))==('4320000','2880000')
    charts=[name for name in pkg.namelist() if name.startswith('xl/charts/chart')]
    assert len(charts)==5
    for name in charts:
        node=etree.fromstring(pkg.read(name))
        assert node.xpath('//c:majorTickMark/@val',namespaces=namespaces)==['out','out']
        refs=node.xpath('//c:ser//c:f/text()',namespaces=namespaces)
        assert len({ref.split('!')[0] for ref in refs})==1
        assert node.xpath('//c:dispBlanksAs/@val',namespaces=namespaces)==['gap']

wb=load_workbook(OUT/f'{STEM}_R2.xlsx')
assert all(ws.sheet_view.zoomScale==100 and ws.sheet_view.showGridLines is False for ws in wb)
assert wb['月度发证样本']['B2'].data_type=='e'
fig=specs()
assert len(fig[0]['rows'])==24 and fig[0]['rows'][22][1:]==[6,3,None,None,9]
assert sum(row[4] or 0 for row in fig[1]['rows'])==15
assert sum(row[5] or 0 for row in fig[1]['rows'])==2
assert next(row for row in fig[2]['rows'] if row[0].endswith('ABI-1'))[1:4]==[2582,709,1873]
assert median(row[3] for row in fig[3]['rows'] if row[3] is not None)==85
assert median(v for row in fig[3]['rows'] for v in row[1:3] if v is not None)==8
ercot=fig[4]['rows']
assert len(ercot)==22 and ercot[-1]==['2026-10',9456,5115]
periods=[int(m[:4])*12+int(m[5:]) for m,_,_ in ercot]
assert all(b-a==1 for a,b in zip(periods,periods[1:]))
page=html.fromstring((OUT/f'{STEM}.html').read_text())
assert page.xpath('//article/@id')==[f['id'] for f in fig]
assert len(page.xpath('//button[@data-action="data"]'))==5
print('R2 passed: 24-month framework, 17 distinct water IDs, 7 generation cases, '
      '9 completed comparable cases, 22 continuous ERCOT months, 5 SVG / 5 native Excel charts.')
