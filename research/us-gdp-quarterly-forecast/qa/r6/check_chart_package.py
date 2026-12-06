"""Check all series palettes and native geometry, and independently source G13e."""
from csv import DictReader
from html.parser import HTMLParser
import json
from math import isclose
from pathlib import Path
import posixpath
import subprocess
import sys
from zipfile import ZipFile

import openpyxl
from openpyxl.utils import range_boundaries
from lxml import etree

THEME={'003296','E65F5F','64D7FF','FAD5D5','00AAEB','9E0000','C00000','B8BEC6'}
STALE={'D55E00','7B2CBF','007D72','123B6D','64788B','B7BDC8'}
PRIOR='2a5410aa7db9c29ab2b5109a7108f8de6b7a9dda'

class Extract(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts=[]
        self.active=False
    def handle_starttag(self,tag,attrs):
        self.active=tag=='script' and dict(attrs).get('id')=='chart-data'
    def handle_data(self,data):
        if self.active:
            self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=='script':
            self.active=False

def decode(html):
    p=Extract()
    p.feed(html)
    payload=json.loads(''.join(p.parts))
    figs=payload['figures']+[payload['all_response_chart']]
    return payload,{r['id']:r for r in figs}

def check(a,b,key,tol=1e-8):
    assert isclose(float(a),float(b),abs_tol=tol,rel_tol=1e-11),(key,a,b)

h,x,d=(Path(x) for x in sys.argv[1:4])
source=h.read_text()
repo=Path(subprocess.check_output(['git','-C',d,'rev-parse','--show-toplevel'],text=True).strip())
prior=subprocess.check_output(['git','-C',repo,'show',f'{PRIOR}:{h.resolve().relative_to(repo)}'],text=True)
payload,figures=decode(source)
_,old=decode(prior)
assert 'G14' not in source and 'G11a' not in source and '2026Q3至Q4增长降速桥' not in source
assert list(figures)==[k for k in old if k!='G14'][:list(old).index('G13b')-1]+['G13e']+[k for k in old if k!='G14'][list(old).index('G13b')-1:]
assert all('#'+c not in source.upper() for c in STALE)
for ident, spec in figures.items():
    assert all(s['color'].lstrip('#').upper() in THEME for s in spec['series']),ident
    if ident!='G13e':
        assert spec['labels']==old[ident]['labels'] and spec['states']==old[ident]['states'],ident
        assert [(s['key'],s['values'],s['kind']) for s in spec['series']]==[
            (s['key'],s['values'],s['kind']) for s in old[ident]['series']],ident

BLUE='003296'
CORAL='E65F5F'
CYAN='00AAEB'
GRAY='B8BEC6'
WINE='9E0000'
expected={
    'G03':[CORAL,CYAN,GRAY,BLUE],'G03b':[CORAL,CYAN,GRAY,BLUE],
    'G07c':[CORAL,CYAN,BLUE],
    'G13c':[BLUE,CORAL],'G13d':[BLUE,CORAL],
    'G15a':[BLUE,CORAL],'G15b':[BLUE,CORAL,CYAN,WINE],
    'G13e':[CYAN,BLUE,CORAL],
}
for i in ('G08a','G08b','G08c','G08d','G08e','G08f'):
    expected[i]=[BLUE,CORAL,CYAN,WINE]
for i,palette in expected.items():
    assert [s['color'].lstrip('#').upper() for s in figures[i]['series']]==palette,(i,palette)
us=figures['G13e']
assert us['mode']=='dual_response'
assert list(map(float,us['labels']))==list(range(-30,31,5))
assert '万亿美元' in us['unit'] and '十亿美元' in us['secondary_unit']
with (d/'wealth_response_us_listed_annual.csv').open(encoding='utf-8-sig') as f:
    amounts={(int(r['year']),float(r['price_shock_pct'])):r for r in DictReader(f)}
for i,s in enumerate(map(float,us['labels'])):
    for series,key,year,k in ((0,'wealth_trillion',2027,'shock_wealth_change_nominal_bn'),
                              (1,'pce_2027',2027,'wealth_pce_gross_change_bn'),
                              (2,'pce_2028',2028,'wealth_pce_gross_change_bn')):
        line=us['series'][series]
        assert line['key']==key
        check(line['values'][i],float(amounts[year,s][k])/(1000 if series==0 else 1),(s,key))
assert len(payload['ai_downloads'])>=20
assert {'wealth_response_us_listed_annual.csv','wealth_response_us_listed_quarterly.csv'}<=set(payload['ai_downloads'])

book=openpyxl.load_workbook(x,data_only=False)
values=openpyxl.load_workbook(x,data_only=True)
assert 'G14' not in book.sheetnames
for sheet in book:
    assert sheet.sheet_view.zoomScale==100 and sheet.sheet_view.showGridLines is False,sheet.title
assert {s.title for s in book if s._charts}==set(figures)

def chart_title(chart):
    return ''.join(x.t for r in chart.title.tx.rich.p for x in r.r)

for ident in figures:
    sheet=book[ident]
    assert len(sheet._charts)==1
    anchor=sheet._charts[0].anchor
    def width(i):
        for col in sheet.column_dimensions.values():
            if col.min<=i+1<=col.max:
                return 0 if col.hidden else int(col.width*7+.5)
        return 64
    def height(i):
        row=sheet.row_dimensions.get(i+1)
        return int((row.height if row and row.height is not None else 15)/.75+.5)
    a,b=anchor._from,anchor.to
    dims=(sum(width(i) for i in range(a.col,b.col))*9525+b.colOff-a.colOff,
          sum(height(i) for i in range(a.row,b.row))*9525+b.rowOff-a.rowOff)
    assert abs(dims[0]-4320000)<18000 and abs(dims[1]-2880000)<18000,(ident,dims)
    dataset=values[ident]
    for j,line in enumerate(figures[ident]['series'],2):
        for r,v in enumerate(line['values'],2):
            if v is None:
                k=dataset.cell(r,j)
                assert k.data_type=='e' and k.value=='#N/A',(ident,j,r,k.value)
            else:
                check(dataset.cell(r,j).value,v,(ident,j,r,'Excel live visible value'))

ns={'c':'http://schemas.openxmlformats.org/drawingml/2006/chart','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
unit_claims=[]
manifest=[]
with ZipFile(x) as z:
    assert z.testzip() is None
    names=[n for n in z.namelist() if n.startswith('xl/charts/chart') and n.endswith('.xml')]
    assert len(names)==len(figures)
    chartmap={chart_title(book[i]._charts[0]):i for i in figures}
    for f in names:
        root=etree.fromstring(z.read(f)); title=''.join(root.xpath('c:chart/c:title//a:t/text()',namespaces=ns))
        ident=chartmap[title]; sheet=book[ident]; spec=figures[ident]
        xmlcolors={v.upper() for v in root.xpath('.//a:srgbClr/@val',namespaces=ns)}
        assert not xmlcolors&STALE,(ident,xmlcolors&STALE)
        scols={v.upper() for v in root.xpath('.//c:ser//a:srgbClr/@val',namespaces=ns)}
        for line in spec['series']:
            col=line['color'].lstrip('#').upper()
            assert col in scols,(ident,line['label'],col,scols)
            manifest.append((ident,line['label'],col,line['kind']))
        for elem in root.xpath('.//c:ser/c:cat//c:f|.//c:ser/c:val//c:f|.//c:ser/c:xVal//c:f|.//c:ser/c:yVal//c:f',namespaces=ns):
            owner,a=elem.text.split('!',1)
            assert owner.strip("'")==ident,(ident,elem.text)
            lo,_,hi,_=range_boundaries(a)
            assert not any(c.hidden and (c.min<=lo<=c.max or c.min<=hi<=c.max) for c in sheet.column_dimensions.values())
        assert all(u=='out' for u in root.xpath('.//c:majorTickMark/@val',namespaces=ns)),ident
        if ident=='G13e':
            scatters=root.xpath('.//c:scatterChart',namespaces=ns)
            assert len(scatters)==2
            observed_y=[a.xpath('c:axId/@val',namespaces=ns)[-1] for a in scatters]
            assert len(set(observed_y))==2
            for node in scatters:
                for s in node.xpath('c:ser',namespaces=ns):
                    domain=s.xpath('c:xVal//c:pt/c:v/text()',namespaces=ns)
                    if len(domain)==13:
                        assert list(map(float,domain))==list(range(-30,31,5))
            zero=[]
            for ax in observed_y:
                node=root.xpath(f'.//c:valAx[c:axId/@val="{ax}"]',namespaces=ns)[0]
                vmin=float(node.xpath('c:scaling/c:min/@val',namespaces=ns)[0])
                vmax=float(node.xpath('c:scaling/c:max/@val',namespaces=ns)[0])
                zero.append(-vmin/(vmax-vmin))
                unit_claims+=node.xpath('c:dispUnits/c:dispUnitsLbl//a:t/text()|c:title//a:t/text()',namespaces=ns)
            check(*zero,'shared dual zero')
            assert any('万亿美元' in u for u in unit_claims) and any('十亿美元' in u and '万亿美元' not in u for u in unit_claims),unit_claims
print(len(figures),'exact figure IDs, verified old plot data, safe colors, anchors and same-sheet native series.')
print(len(manifest),'matched semantic series colors; G13e independent 39 points, XY interval, two scales, zero and units:',unit_claims)
