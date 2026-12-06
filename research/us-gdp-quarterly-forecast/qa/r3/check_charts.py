"""Verify native chart plot points, visible data, signed contributions and primary CSV sources."""
from html.parser import HTMLParser
import json
from math import fsum
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from lxml import etree
import openpyxl
from openpyxl.utils.cell import range_boundaries, get_column_letter
from csv import DictReader
from math import isclose


def rows(path):
    with path.open(encoding='utf-8-sig',newline='') as stream:
        return list(DictReader(stream))


def verify(a,b,key,tol=1e-8):
    assert isclose(float(a),float(b),abs_tol=tol,rel_tol=1e-11),(key,a,b)


class DataScript(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.active=False
        self.payload=[]

    def handle_starttag(self, tag, attrs):
        self.active=tag=='script' and dict(attrs).get('id')=='chart-data'

    def handle_data(self, data):
        if self.active:
            self.payload.append(data)

    def handle_endtag(self, tag):
        if tag=='script':
            self.active=False


html,xlsx,data=(Path(x) for x in sys.argv[1:4])
parser=DataScript()
parser.feed(html.read_text())
panels=json.loads(''.join(parser.payload))['figures']
ids=[x['id'] for x in panels]
assert ids[:3]==['G03','G02','G03b'] and 'G11a' not in ids and len(ids)==len(set(ids))==29
assert ids.index('G12d') < ids.index('G09b')
historical_ids=['G12a','G12b','G12c','G12d']
history=[x for x in panels if x['id'] in historical_ids]
assert len({tuple(x['ticks']) for x in history})==1
assert len({tuple(x['labels']) for x in history})==1
assert history[0]['labels'][0]=='2022Q1' and history[0]['labels'][-1]=='2029Q4'
assert [(x['states'][18],x['states'][19],x['states'][20]) for x in history]==[('actual','nowcast','forecast')]*4
color_expect={'ai_direct_pp':'D55E00','ai_wealth_pp':'7B2CBF','non_ai_pp':'B7BDC8',
              'gdp_qoq_saar_pct':'123B6D','gdp_calendar_pct':'123B6D','ai_total_pp':'123B6D'}

book=openpyxl.load_workbook(xlsx,data_only=True)
assert [x for x in book.sheetnames if x in ids]==ids
assert 'G11a' not in book.sheetnames
form=openpyxl.load_workbook(xlsx,data_only=False)
state_labels={'actual':'实际','nowcast':'即时估计','forecast':'预测','conditional':'条件规格'}
counts=dict(panels=len(panels),numeric=0,missing=0,stack=0,source=0,formula=0)
simple_source={
    **{x:('quarterly_ai_bridge.csv','quarter','base') for x in ('G03','G07a','G07b','G07c')},
    'G03b':('annual_ai_bridge.csv','year','base'),
    **{x:('ai_wealth_history_charts.csv','quarter',None) for x in historical_ids},
    'G09a':('ai_investment_mechanism_quarterly.csv','quarter',None),
    'G09d':('ai_investment_shock_mechanism_quarterly.csv','quarter',None),
    **{x:('ai_wealth_mechanism_quarterly.csv','quarter',None) for x in ('G09b','G09c')},
    **{x:('quarterly.csv','quarter','base') for x in ('G01','G02','G06a')},
    'G06b':('annual.csv','year','base'),
}
simple_tables={i:{r[t]:r for r in rows(data/f) if s is None or r['scenario']==s}
               for i,(f,t,s) in simple_source.items()}
shock_map={'G08a':('quarterly','quarter','gdp_qoq_saar_pct'),'G08b':('quarterly','quarter','gdp_growth_diff_pp'),
           'G08c':('annual','year','gdp_calendar_pct'),'G08d':('annual','year','gdp_growth_diff_pp'),
           'G08e':('quarterly','quarter','gdp_level_diff_pct'),'G08f':('annual','year','gdp_level_diff_pct')}
shock_index={i:{(r[t],r['scenario']):r[k] for r in rows(data/f'ai_shock_{f}.csv')}
             for i,(f,t,k) in shock_map.items()}
stress={(r['year'],round(float(r['ai_investment_growth_2027_pct']),6),r['stock_drop_pct']):r
        for r in rows(data/'ai_stress_annual.csv')}
sensitivity_label={
    '中心':'center','财富低':'wealth_low','财富高':'wealth_high','早期趋势':'earlier_fit',
    '近期趋势':'later_fit','原始管线':'unscaled_project_pipeline','反馈弱':'feedback_weak','反馈强':'feedback_strong',
}
sensitivity={(r['specification'],r['scenario']):r['gdp_growth_diff_pp'] for r in rows(data/'ai_gdp_sensitivity.csv')
             if r['year']=='2027'}
external={(r['institution'],r['period'],r['metric']):r for r in rows(data/'external.csv')}
raw_q={(r['quarter'],r['scenario']):r for r in rows(data/'quarterly.csv')}
raw_a={(r['year'],r['scenario']):r for r in rows(data/'annual.csv')}


def canonical(i,t,k):
    if i in simple_tables:
        r=simple_tables[i][t]
        if k.endswith('_trn'):
            return float(r[k.removesuffix('_trn')+'_bn'])/1000
        return r[k]
    if i in shock_map:
        return shock_index[i][t,k.split('_',1)[0]]
    if i in ('G10a','G10b'):
        kind,y,drop=k.split('_')
        return stress[y,round(float(t),6),drop]['gdp_calendar_pct' if kind=='pct' else 'gdp_level_diff_pct']
    if i=='G11a':
        return sensitivity[sensitivity_label[t],k]
    if i=='G04' and k!='base_turn':
        return raw_q.get((t,k.removesuffix('_pct')),{}).get('gdp_qoq_saar_pct','')
    if i in ('G05a','G05b','G05c'):
        metric={'G05a':'qoq_saar_pct','G05b':'calendar_yoy_pct','G05c':'q4q4_pct'}[i]
        if k=='author':
            fn=raw_q if i=='G05a' else raw_a
            f={'G05a':'gdp_qoq_saar_pct','G05b':'gdp_calendar_pct','G05c':'gdp_q4q4_pct'}[i]
            return fn[t,'base'][f]
        rec=external.get((k,t,metric))
        return rec['value'] if rec else ''
    raise KeyError((i,t,k))


borders=0
for spec in panels:
    i=spec['id']; ws=book[i]; wsf=form[i]
    assert str(ws['A1'].value)=='时期'
    assert ws.sheet_view.showGridLines is False and ws.sheet_view.zoomScale==100
    assert len(wsf._charts)==1
    anchor=wsf._charts[0].anchor
    def width(idx):
        for col in wsf.column_dimensions.values():
            if col.min<=idx+1<=col.max:
                return 0 if col.hidden else int(col.width*7+.5)
        return 64
    def height(idx):
        row=wsf.row_dimensions.get(idx+1)
        return int((row.height if row and row.height is not None else 15)/.75+.5)
    first,last=anchor._from,anchor.to
    width_emu=sum(width(i) for i in range(first.col,last.col))*9525+last.colOff-first.colOff
    height_emu=sum(height(i) for i in range(first.row,last.row))*9525+last.rowOff-first.rowOff
    assert (width_emu,height_emu)==(4320000,2880000),(i,width_emu,height_emu)

    curves=spec['series']
    for row_index,(t,state,ai_estimate) in enumerate(zip(spec['labels'],spec['states'],spec['ai_estimates']),2):
        if spec['mode']=='response':
            verify(ws.cell(row_index,1).value,t,(i,'numeric stress option'))
        else:
            assert str(ws.cell(row_index,1).value)==t,(i,t)
        want=spec.get('status_notes',['']*len(spec['labels']))[row_index-2] or (
            '历史AI估计' if ai_estimate and state=='actual' else state_labels[state])
        assert ws.cell(row_index,len(curves)+3).value==want,(i,t,state,want)
        for j,curve in enumerate(curves,2):
            value=curve['values'][row_index-2]
            cell=ws.cell(row_index,j)
            formula=wsf.cell(row_index,j).value
            if value is None:
                assert cell.value=='#N/A' and cell.data_type=='e' and formula=='=NA()',(i,t,curve['key'],cell.value)
                counts['missing']+=1
            else:
                verify(cell.value,value,(i,t,curve['key'],'html to visible xlsx'))
                source=f"'{formula.split('!')[0].lstrip('=').strip(chr(39))}'"
                address=formula.split('!')[-1]
                assert re.fullmatch('[A-Z]+[0-9]+',address) and source[1:-1] in book.sheetnames,formula
                verify(book[source[1:-1]][address].value,value,(i,t,curve['key'],'xlsx source ref'))
                counts['formula']+=1
                counts['numeric']+=1
            if curve['key']!='base_turn':
                source=canonical(i,t,curve['key'])
                if value is None:
                    assert source=='',(i,t,curve['key'],source)
                else:
                    verify(value,source,(i,t,curve['key'],'canonical CSV values'))
                counts['source']+=1
        if spec['mode']=='stack':
            subs=[x['values'][row_index-2] for x in curves if x['kind']=='column']
            total=next(x['values'][row_index-2] for x in curves if x['kind']=='line')
            verify(fsum(subs),total,(i,t,'signed stack'))
            counts['stack']+=1
    if i in ('G03','G03b','G07c'):
        assert spec['mode']=='stack' and spec['saturated_columns']
        for curve in curves:
            assert curve['color'].lstrip('#').upper()==color_expect[curve['key']]
        if i=='G07c':
            curve_types={row['key']:row['kind'] for row in curves}
            assert curve_types=={'ai_direct_pp':'column','ai_wealth_pp':'column','ai_total_pp':'line'}
    if i=='G03':
        assert len(spec['labels'])==32 and spec['labels'][0]=='2022Q1' and spec['labels'][-1]=='2029Q4'
    if i=='G03b':
        assert spec['labels'][0]=='2023'
    if i=='G09a':
        assert len(spec['labels'])==32
    if spec['mode']=='response':
        assert all(float(a)<float(b) for a,b in zip(spec['labels'],spec['labels'][1:]))
        assert len(spec['labels'])==6

with ZipFile(xlsx) as z:
    chart_files=[k for k in z.namelist() if k.startswith('xl/charts/chart') and k.endswith('.xml')]
    assert len(chart_files)==len(panels)
    spec_by_title={r['title']:r for r in panels}
    ns={'c':'http://schemas.openxmlformats.org/drawingml/2006/chart','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
    for filename in chart_files:
        chart=etree.fromstring(z.read(filename))
        title=''.join(chart.xpath('c:chart/c:title//a:t/text()',namespaces=ns))
        spec=spec_by_title[title]
        i=spec['id']
        for node in chart.xpath('.//c:valAx/c:numFmt',namespaces=ns):
            assert node.get('sourceLinked')=='0' and re.fullmatch(r'0(?:\.0+)?',node.get('formatCode')),(title,node.attrib)
        if spec['mode']=='response':
            assert chart.xpath('.//c:scatterChart',namespaces=ns),(i,'numeric scatter')
        assert all(t.get('val')=='out' for t in chart.xpath('.//c:majorTickMark',namespaces=ns)),i
        for n in chart.xpath('.//c:ser/c:val//c:f|.//c:ser/c:cat//c:f|.//c:ser/c:xVal//c:f|.//c:ser/c:yVal//c:f',namespaces=ns):
            worksheet,reference=n.text.split('!',1)
            assert worksheet.strip("'")==i,(title,n.text)
            c0,_,c1,_=range_boundaries(reference)
            for col in form[i].column_dimensions.values():
                if col.min<=c0<=col.max or col.min<=c1<=col.max:
                    assert not col.hidden,(i,n.text,col.min,col.max)
        if i in ('G03','G03b','G07c'):
            assert chart.xpath('.//c:barChart/c:grouping/@val',namespaces=ns)==['stacked']
            colors=set(chart.xpath('.//c:ser/c:spPr//a:srgbClr/@val',namespaces=ns))
            assert set(color_expect[c['key']] for c in spec['series'])<=colors,(i,colors)
        borders+=len(chart.xpath('.//c:ser/c:errBars',namespaces=ns))
print('HTML, active plot cells, live workbook source formulas and primary canonical CSVs:',counts)
print('Native forecast divider series:',borders)
