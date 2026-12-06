"""Check chart data, editable Office objects, state coverage and source references."""
import csv
from datetime import date
from pathlib import Path
import re
from zipfile import ZipFile

from lxml import etree
from openpyxl import load_workbook
from pptx import Presentation
from pptx.util import Pt

ROOT = Path(__file__).resolve().parent
STEM = '选后审批变化_20261206'
OUT = ROOT / '成品'
NS = {'c': 'http://schemas.openxmlformats.org/drawingml/2006/chart',
      'xdr': 'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing'}

def rows(name):
    with (ROOT/'data'/f'{name}.csv').open(encoding='utf-8-sig') as file:
        return list(csv.reader(file))[1:]

def unique(items):
    return len(set(items)) == len(items)

states = rows('50州')
assert len(states) == 50 and unique([row[0] for row in states])
sources = {row[0] for row in rows('来源')}
events = rows('事件')
assert unique([row[0] for row in events])
for row in events:
    assert set(row[16].split()) <= sources, row[0]
assert len(rows('水务')) == 17 and unique([row[0] for row in rows('水务')])
permit = rows('得州样本')
assert unique([row[0] for row in permit])
abi = next(row for row in permit if row[0] == 'TX-ABI1')
assert (date.fromisoformat(abi[10]) - date.fromisoformat(abi[6])).days == 342
assert int(abi[13]) - int(abi[12]) == 1873
standard = sorted((date.fromisoformat(row[10])-date.fromisoformat(row[6])).days
                  for row in permit if row[4]=='EGU标准许可' and row[6] and row[10])
assert standard == [63,69,85,93,106]
survey = rows('ERCOT问卷')
assert sum(int(row[1]) for row in survey) == 429
assert sum(int(row[1]) for row in survey[2:]) == 243
assert round(sum(float(row[2]) for row in survey),1) == 177.4
assert round(sum(float(row[2]) for row in survey[2:]),1) == 166.1
assert round(100*166.1/177.4,1) == 93.6

xlsx = OUT / f'{STEM}.xlsx'
book = load_workbook(xlsx)
assert all(s.sheet_view.zoomScale == 100 and s.sheet_view.showGridLines is False for s in book)
assert len(book['政策图表'].tables) == 5
with ZipFile(xlsx) as package:
    assert package.testzip() is None
    chart_paths = [name for name in package.namelist() if re.fullmatch(r'xl/charts/chart\d+.xml',name)]
    anchors = [name for name in package.namelist() if re.fullmatch(r'xl/drawings/drawing\d+.xml',name)]
    assert len(chart_paths)==len(anchors)==2
    for name in anchors:
        node=etree.fromstring(package.read(name)).find('.//xdr:ext',NS)
        assert (node.get('cx'),node.get('cy')) == ('4320000','2880000')
    for name in chart_paths:
        root=etree.fromstring(package.read(name))
        refs = root.xpath('//c:ser//c:f/text()',namespaces=NS)
        assert any('$A$2:$A$8' in ref for ref in refs)
        assert any('$B$2:$B$8' in ref for ref in refs)
        assert root.xpath('//c:majorTickMark/@val',namespaces=NS) == ['out','out']

pptx = OUT / f'{STEM}.pptx'
presentation=Presentation(pptx)
assert len(presentation.slides)==11
chart_values=[]
for slide in presentation.slides:
    assert slide.slide_layout.name=='内容三级标题'
    paragraphs=slide.placeholders[1].text_frame.paragraphs
    assert len(paragraphs)==2
    for para in paragraphs:
        assert para.runs[0].font.bold
        assert all(run.font.size==Pt(16) for run in para.runs)
        assert para._p.xpath('./a:pPr/a:buChar/@char')==['■']
    for shape in slide.shapes:
        if shape.has_chart:
            chart_values.append(list(shape.chart.series[0].values))
assert chart_values==[[float(row[2]) for row in survey],[int(row[1]) for row in survey]]
with ZipFile(pptx) as package:
    assert package.testzip() is None
    assert len([name for name in package.namelist() if name.startswith('ppt/embeddings/')])==2
print(f'{len(states)} states; {len(events)} event/observation rows; {len(sources)} sources; '
      f'{len(permit)} sampled files; {len(presentation.slides)} slides; '
      f'{len(book.sheetnames)} worksheets; 2 native charts per Office format; 5 editable policy tables')
