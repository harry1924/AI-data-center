"""Check two R5 payloads and their editable Excel charts against frozen model outputs."""
from csv import DictReader
from html.parser import HTMLParser
import json
from math import isclose, fsum
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from lxml import etree
import openpyxl
from openpyxl.utils.cell import range_boundaries


def near(a,b,tag,tol=1e-8):
    assert isclose(float(a),float(b),abs_tol=tol,rel_tol=1e-11),(tag,a,b)

class JsonScript(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts=[]
        self.inside=False

    def handle_starttag(self,tag,attrs):
        self.inside=tag=='script' and dict(attrs).get('id')=='chart-data'

    def handle_data(self,data):
        if self.inside:
            self.parts.append(data)

    def handle_endtag(self,tag):
        if tag=='script':
            self.inside=False

def rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(DictReader(f))

html,work,d=(Path(x) for x in sys.argv[1:4])
parser=JsonScript(); parser.feed(html.read_text())
payload=json.loads(''.join(parser.parts))
panels=payload['figures']
ids=[p['id'] for p in panels]
assert len(ids)==len(set(ids)) and 'G11a' not in ids
assert ids.index('G07c')<ids.index('G15a')<ids.index('G15b')<ids.index('G13a')
panels={p['id']:p for p in panels}
a=panels['G15a']; b=panels['G15b']
sources=[r for r in rows(d/'ai_stress_annual.csv') if float(r['stock_drop_pct'])==0]
annual={(r['year'],r['investment_case']):r for r in sources}
quarterly={(r['quarter'],r['investment_case']):r for r in rows(d/'ai_stress_quarterly.csv')
           if float(r['stock_drop_pct'])==0}
cases=['-20','0','25','50','minus10pp','base']
assert len(a['labels'])==6 and len(a['series'])==2 and a['mode']=='response'
for label,case in zip(a['labels'],cases):
    near(label,annual['2027',case]['ai_investment_growth_2027_pct'],('annual actual numeric x',case))
for year in ('2027','2028'):
    series=next(s for s in a['series'] if year in s['label'] or year in s['key'])
    for y,case in zip(series['values'],cases):
        near(y,annual[year,case]['gdp_calendar_pct'],('year',year,case))
periods=['2026Q4']+[f'{y}Q{q}' for y in range(2027,2030) for q in range(1,5)]
assert b['labels']==periods and len(b['series'])==4
assert len({s['color'] for s in b['series']})==4
for case in ('base','50','25','0'):
    expected=[float(quarterly[q,case]['gdp_qoq_saar_pct']) for q in periods]
    matching=[s for s in b['series'] if all(isclose(x,y,abs_tol=1e-8) for x,y in zip(s['values'],expected))]
    assert len(matching)==1,(case,expected)
assert len({s['values'][0] for s in b['series']})==1

forms=openpyxl.load_workbook(work,data_only=False)
values=openpyxl.load_workbook(work,data_only=True)
assert forms.sheetnames.index('G07c')<forms.sheetnames.index('G15a')<forms.sheetnames.index('G15b')<forms.sheetnames.index('G13a')
native_titles={}
for ident in ('G15a','G15b'):
    spec=panels[ident]; sheet=forms[ident]; data=values[ident]
    assert len(sheet._charts)==1 and sheet.sheet_view.showGridLines is False and sheet.sheet_view.zoomScale==100
    chart=sheet._charts[0]
    anchor=chart.anchor
    start,end=anchor._from,anchor.to
    def width(i):
        for column in sheet.column_dimensions.values():
            if column.min<=i+1<=column.max:
                return 0 if column.hidden else int(column.width*7+.5)
        return 64
    def height(i):
        row=sheet.row_dimensions.get(i+1)
        return int((row.height if row and row.height is not None else 15)/.75+.5)
    w=fsum(width(i) for i in range(start.col,end.col))*9525+end.colOff-start.colOff
    h=fsum(height(i) for i in range(start.row,end.row))*9525+end.rowOff-start.rowOff
    assert (w,h)==(4320000,2880000),(ident,w,h)
    for j,row in enumerate(spec['series'],2):
        for r,y in enumerate(row['values'],2):
            near(data.cell(r,j).value,y,(ident,r,j,'Excel cache'))
            expr=sheet.cell(r,j).value
            assert isinstance(expr,str) and expr.startswith('=') and '!' in expr
            target,cell=expr[1:].split('!',1)
            near(values[target.strip("'")][cell].value,y,(ident,r,j,'Excel live source'))
    owner_title=''.join(z.t for par in chart.title.tx.rich.p for z in par.r)
    assert 'GDP' in owner_title and ('全年' in owner_title if ident=='G15a' else '环比折年' in owner_title),owner_title
    native_titles[ident]=owner_title

ns={'c':'http://schemas.openxmlformats.org/drawingml/2006/chart','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
xml={}
with ZipFile(work) as archive:
    for filename in archive.namelist():
        if not filename.startswith('xl/charts/chart') or not filename.endswith('.xml'):
            continue
        tree=etree.fromstring(archive.read(filename))
        title=''.join(tree.xpath('c:chart/c:title//a:t/text()',namespaces=ns))
        if title in native_titles.values():
            xml[title]=tree
assert len(xml)==2
for ident in ('G15a','G15b'):
    spec=panels[ident]
    tree=xml[native_titles[ident]]
    for axis in tree.xpath('.//c:valAx/c:numFmt',namespaces=ns):
        assert axis.get('sourceLinked')=='0'
    assert all(y=='out' for y in tree.xpath('.//c:majorTickMark/@val',namespaces=ns))
    sizes=tree.xpath('c:chart/c:title//a:rPr/@sz',namespaces=ns)
    labels=tree.xpath('c:chart/c:legend//a:defRPr/@sz',namespaces=ns)
    assert sizes==['1700'] and labels==['1400'],(ident,sizes,labels)
    assert 'Microsoft YaHei' in tree.xpath('c:chart/c:title//a:latin/@typeface',namespaces=ns)
    for item in tree.xpath('.//c:ser/c:cat//c:f|.//c:ser/c:val//c:f|.//c:ser/c:xVal//c:f|.//c:ser/c:yVal//c:f',namespaces=ns):
        name,reference=item.text.split('!',1)
        assert name.strip("'")==ident,item.text
        c0,_,c1,_=range_boundaries(reference)
        assert not any(col.hidden and col.min<=c0<=col.max for col in forms[ident].column_dimensions.values())
        assert not any(col.hidden and col.min<=c1<=col.max for col in forms[ident].column_dimensions.values())
    if ident=='G15a':
        scatter=tree.xpath('.//c:scatterChart/c:ser',namespaces=ns)
        assert len(scatter)>=2
        for n, ser in enumerate(scatter[:2]):
            x=ser.xpath('c:xVal/c:numRef/c:numCache/c:pt/c:v/text()',namespaces=ns)
            assert len(x)==6,(n,x)
            for value,label in zip(x,spec['labels']):
                near(value,label,(n,'native x axis'))
    else:
        assert len(tree.xpath('.//c:lineChart/c:ser',namespaces=ns))>=4
print('64 visible plotted values and six native numeric x values match the existing zero-stock scenarios.')
print('Two 12×8 cm native charts, first XY numeric and second chronological, live same-sheet visible data, exact fonts, outward ticks and placement checked.')
