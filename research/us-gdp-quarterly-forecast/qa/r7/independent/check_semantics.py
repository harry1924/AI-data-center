"""R7 semantic colors, ordered severity and matching native paths and viewport geometry."""
import csv
import json
import re
import sys
from math import isclose
from pathlib import Path
from zipfile import ZipFile
from lxml import etree
from openpyxl import load_workbook

h,x,s=(Path(a) for a in sys.argv[1:4])
data=json.loads(re.search(r'<script id="chart-data" type="application/json">(.*?)</script>',h.read_text(),re.S).group(1))
figures={i['id']:i for i in data['figures']+[data['all_response_chart']]}
series={i:{s['key']:s for s in j['series']} for i,j in figures.items()}
def color(chart,key):
    return series[chart][key]['color'].upper()
BLUE='003296'
CORAL='E65F5F'
AXIS='5B9BD5'
AI=['G03','G03b','G07c']
assert len({color(i,'ai_direct_pp') for i in AI+['G09a']})==1
assert len({color(i,'ai_wealth_pp') for i in AI}|{color('G12d','wealth_ai_gdp_growth_pp')})==1
assert len({color(i,'non_ai_pp') for i in ('G03','G03b')})==1
assert color('G03','non_ai_pp')!='#B8BEC6'
assert len({color('G07a','ai_real_bn'),color('G07b','ai_real_yoy_pct'),color('G09b','wealth_gap_real_trn')})==1
assert len({color('G07a','ai_nominal_bn'),color('G07b','ai_nominal_yoy_pct'),color('G09b','wealth_gap_nominal_trn')})==1
assert color('G02','fixed_pp')!=color('G02','inventory_pp')
assert figures['G02']['saturated_columns']
assert figures['G01']['band']['color'].upper()==color('G01','gdp_qoq_saar_pct')
assert .15<=figures['G01']['band']['opacity']<=.20
for i in ('G13a','G13b'):
    assert color(i,'price_return_pct')=='#'+BLUE and color(i,'gdp_contribution_pp')=='#'+CORAL
assert color('G13e','pce_2027')==color('G13c','diff_2027')==color('G13d','diff_2027')==color('G15a','gdp_2027')
assert color('G13e','pce_2028')==color('G13c','diff_2028')==color('G13d','diff_2028')==color('G15a','gdp_2028')
def luminance(hex):
    orig=[int(hex[i:i+2],16)/255 for i in (1,3,5)]
    linear=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in orig]
    return sum(v*c for v,c in zip(linear,(.2126,.7152,.0722)))
for ident in ('G10a','G10b','G15b'):
    paths=list(series[ident].values())
    assert all('dash' in line for line in paths[1:])
    assert len({line['dash'] for line in paths[1:]})==3
    levels=[luminance(line['color']) for line in paths[1:]]
    assert levels==sorted(levels,reverse=True),levels
    print(ident,'severity color/dash and luminance',[(c['label'],c['color'],c.get('dash')) for c in paths],levels)
manifest=list(csv.DictReader(s.open()))
for ident,lines in series.items():
    if ident in ('G13c','G13d'):
        variant='AI8' if ident=='G13c' else '含海外'
        rows=[r for r in manifest if r['chart_id']=='G13c' and r['variant']==variant]
    else:
        rows=[r for r in manifest if r['chart_id']==ident]
    assert rows,ident
    recorded={r['series_key']:r['hex'].upper() for r in rows}
    assert all(recorded.get(key)==v['color'].upper() for key,v in lines.items()),(ident,recorded)
print('36 matching manifest color mappings, including both G13c scopes.')

N={'c':'http://schemas.openxmlformats.org/drawingml/2006/chart','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
book=load_workbook(x)
chart_title=lambda ch:''.join(r.t for p in ch.title.tx.rich.p for r in p.r)
parser=lambda root,q:root.xpath(q,namespaces=N)
chartmap={chart_title(book[i]._charts[0]):i for i in figures}
assert len(chartmap)==36
for sheet in book:
    assert sheet.sheet_view.zoomScale==100 and sheet.sheet_view.showGridLines is False,sheet.title

def position(sheet,anchor):
    def width(i):
        for col in sheet.column_dimensions.values():
            if col.min<=i+1<=col.max:
                return 0 if col.hidden else int(col.width*7+.5)
        return 64
    def height(i):
        row=sheet.row_dimensions.get(i+1)
        return int((row.height if row and row.height is not None else 15)/.75+.5)
    a,b=anchor._from,anchor.to
    return(sum(width(i) for i in range(a.col,b.col))*9525+b.colOff-a.colOff,
           sum(height(i) for i in range(a.row,b.row))*9525+b.rowOff-a.rowOff)

with ZipFile(x) as z:
    assert z.testzip() is None
    for f in (n for n in z.namelist() if re.fullmatch(r'xl/charts/chart\d+\.xml',n)):
        root=etree.fromstring(z.read(f))
        i=chartmap[''.join(parser(root,'c:chart/c:title//a:t/text()'))]
        chart=book[i]._charts[0]
        assert tuple(round(emu/360000,2) for emu in position(book[i],chart.anchor))==(12,8),i
        assert all(v=='out' for v in parser(root,'.//c:majorTickMark/@val')),i
        assert parser(root,'c:chart/c:title//a:srgbClr/@val')[0]==BLUE,i
        assert all(v==AXIS for v in parser(root,'.//c:catAx/c:spPr/a:ln/a:solidFill/a:srgbClr/@val|.//c:valAx/c:spPr/a:ln/a:solidFill/a:srgbClr/@val')),i
        colors={v.upper() for v in parser(root,'.//c:ser/c:spPr//a:srgbClr/@val|.//c:ser/c:marker//a:srgbClr/@val')}
        assert all(v['color'].lstrip('#').upper() in colors for v in series[i].values()),(i,colors)
        if i=='G01':
            opacity=parser(root,'.//c:areaChart/c:ser/c:spPr/a:solidFill/a:srgbClr/a:alpha/@val')
            assert opacity==['18000','18000'],opacity
            assert parser(root,'.//c:areaChart/c:ser/c:spPr/a:solidFill/a:srgbClr/@val')==[BLUE,BLUE]
        if i=='G02':
            assert not parser(root,'.//c:barChart/c:ser/c:spPr//a:alpha')
            assert all(parser(v,'c:spPr/a:ln/a:noFill') for v in parser(root,'.//c:barChart/c:ser'))
        if i in ('G10a','G10b','G15b'):
            dash=parser(root,'.//c:ser/c:spPr/a:ln/a:prstDash/@val')
            assert {'dash','lgDash','dashDot'}<=set(dash),(i,dash)
        if i=='G13e':
            scales=[ax for ax in parser(root,'.//c:valAx') if parser(ax,'c:dispUnits/c:dispUnitsLbl')]
            assert len(scales)==2
            minmax=[(float(parser(a,'c:scaling/c:min/@val')[0]),float(parser(a,'c:scaling/c:max/@val')[0])) for a in scales]
            assert isclose(-minmax[0][0]/(minmax[0][1]-minmax[0][0]),-minmax[1][0]/(minmax[1][1]-minmax[1][0]))
        print(i,','.join(sorted(colors)))
print('36 native chart color mappings, 12 × 8 cm geometry, all outward ticks and 96 sheet zoom/grid rules confirmed.')
