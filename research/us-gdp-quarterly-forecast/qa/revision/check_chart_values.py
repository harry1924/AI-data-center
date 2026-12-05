"""Compare independently delivered HTML values with chart-sheet caches and source closures."""
from html.parser import HTMLParser
import json
from math import fsum
from pathlib import Path
import sys
import zipfile

import openpyxl
from lxml import etree

from check_shocks import near
from check_annual import read


class DataScript(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.active = False
        self.payload = []

    def handle_starttag(self, tag, attrs):
        self.active = tag == 'script' and dict(attrs).get('id') == 'chart-data'

    def handle_data(self, data):
        if self.active:
            self.payload.append(data)

    def handle_endtag(self, tag):
        if tag == 'script':
            self.active = False


p = DataScript()
p.feed(Path(sys.argv[1]).read_text())
panels = json.loads(''.join(p.payload))['figures']
book = openpyxl.load_workbook(sys.argv[2],data_only=True)
states = {'actual':'已公布','nowcast':'即时估计','forecast':'预测'}
counts = {'panels':len(panels),'numeric':0,'missing':0,'stack':0}
for spec in panels:
    sheet = book[spec['id']]
    curves = spec['series']
    for i,label in enumerate(spec['labels']):
        row = i+2
        assert str(sheet.cell(row,1).value) == label, (spec['id'],label)
        assert sheet.cell(row,len(curves)+3).value == states[spec['states'][i]]
        for j,curve in enumerate(curves):
            value = curve['values'][i]
            cell = sheet.cell(row,j+2)
            if value is None:
                assert cell.value == '#N/A' and cell.data_type == 'e', (spec['id'],label,curve['label'],cell.value)
                counts['missing'] += 1
            else:
                near(cell.value,value,(spec['id'],label,curve['label']))
                counts['numeric'] += 1
        if spec['mode'] == 'stack':
            lines = [x['values'][i] for x in curves if x['kind']=='line' and x['values'][i] is not None]
            if lines:
                bars = [x['values'][i] for x in curves if x['kind']=='column']
                assert len(lines)==1 and all(x is not None for x in bars), (spec['id'],label)
                near(fsum(bars),lines[0],(spec['id'],label,'closed signed stacks'))
                counts['stack'] += 1
data = Path(sys.argv[3])
qbridge = {r['quarter']:r for r in read(data/'quarterly_ai_bridge.csv') if r['scenario']=='base'}
abridge = {r['year']:r for r in read(data/'annual_ai_bridge.csv') if r['scenario']=='base'}
qshocks = {(r['quarter'],r['scenario']):r for r in read(data/'ai_shock_quarterly.csv')}
ashocks = {(r['year'],r['scenario']):r for r in read(data/'ai_shock_annual.csv')}
source_points = 0
for spec in panels:
    identifier = spec['id']
    for curve in spec['series']:
        for label,value in zip(spec['labels'],curve['values']):
            key=curve['key']
            if identifier in ('G03','G03b','G07a','G07b','G07c'):
                source=(abridge if identifier=='G03b' else qbridge)[label][key]
            elif identifier in ('G08a','G08b','G08c','G08d'):
                case,_=key.split('_',1)
                frame,metric=(qshocks,'gdp_qoq_saar_pct') if identifier in ('G08a','G08b') else (ashocks,'gdp_calendar_pct')
                source=frame[label,case][metric if identifier in ('G08a','G08c') else 'gdp_growth_diff_pp']
            else:
                continue
            if value is None:
                assert source=='',(identifier,label,key,source)
            else:
                near(value,source,(identifier,label,key,'canonical CSV match'))
            source_points+=1
    if identifier=='G03':
        assert spec['labels'][0]=='2022Q1' and spec['labels'][-1]=='2029Q4' and len(spec['labels'])==32
    if identifier=='G03b':
        assert spec['labels'][0]=='2023'
print('Core HTML series compared to their frozen canonical CSVs:',source_points)
with zipfile.ZipFile(sys.argv[2]) as arc:
    files = [name for name in arc.namelist() if name.startswith('xl/charts/chart') and name.endswith('.xml')]
    assert len(files)==len(panels)
    formats = {}
    titles = {spec['title']:spec for spec in panels}
    seams = 0
    for name in files:
        chart = etree.fromstring(arc.read(name))
        ns = {'c':'http://schemas.openxmlformats.org/drawingml/2006/chart',
              'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
        title = ''.join(chart.xpath('c:chart/c:title//a:t/text()',namespaces=ns))
        val_formats = chart.xpath('.//c:valAx/c:numFmt',namespaces=ns)
        assert val_formats and all(x.get('formatCode') in (('0','0.0','0.00') if '增长差' in title else ('0','0.0')) and
                                   x.get('sourceLinked') == '0' for x in val_formats), title
        formats[title] = [x.get('formatCode') for x in val_formats]
        spec = titles[title]
        start = next((i for i,s in enumerate(spec['states']) if s!='actual'),None)
        seams_xml = chart.xpath('.//c:ser[c:errBars]',namespaces=ns)
        if start is not None and start>0:
            assert len(seams_xml)==1,(title,start)
            point=seams_xml[0]
            assert point.xpath('c:val//c:pt/@idx',namespaces=ns)==[str(start)],title
            assert point.xpath('c:errBars/c:errValType/@val',namespaces=ns)==['cust'],title
            assert point.xpath('c:errBars/c:spPr/a:ln/a:prstDash/@val',namespaces=ns)==['dash'],title
            seams += 1
        else:
            assert not seams_xml,title
    print('Native dashed forecast dividers at correct starts:',seams)
print('HTML-to-workbook cached data comparison:', counts)
print('Value-axis formats independent of source:', formats)
