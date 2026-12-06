"""Cross-check R3 data, stage semantics, workbook chart geometry and references."""
from datetime import date
import re
from statistics import median
from zipfile import ZipFile

from lxml import etree, html
from openpyxl import load_workbook

from build_r3 import BASE, OUT, STEM, OUTPUT_XLSX, INTERVAL_NOTE, PA_NOTE, project_rows, read

project=project_rows()
observed=[[row['days'] for row in project if row['group']==n] for n in range(4)]
assert [len(g) for g in observed]==[2,2,5,1]
assert [median(g) for g in observed]==[20.5,3.5,85,342]
assert sorted(observed[2])==[63,69,85,93,106]
assert sorted(row['wait'] for row in project if row['group']==2)==[3,3,3,5,7]

water=read('water_states')
assert len(water)==len({row['授权号'] for row in water})==17
assert sum(row['类别']=='施工雨水' for row in water)==15
assert sum(row['类别']=='混凝土生产相关一般许可（废水）' for row in water)==2
assert all(row['暂停快照日']=='2026-11-02' and row['已有效快照日']=='2026-11-13'
           and row['暂停快照状态']=='SUSPENDED' and row['已有效快照状态']=='ACTIVE'
           and not row['精确恢复日'] for row in water)
assert all(row['决定日']>'2026-11-13' for row in read('air_decisions'))

cap={row['项目']:row for row in read('capacity')}
for project, expected in [('Evolve',1605),('ABI-1',1873)]:
    row=cap[project]
    assert float(row['案卷主值MW'])-float(row['既有授权MW'])==expected
    assert float(row['核实净增MW'])==expected

ercot=read('ercot')
assert len(ercot)==22
month=[date.fromisoformat(row['month']+'-01') for row in ercot]
cursor=[m.year*12+m.month for m in month]
assert all(b-a==1 for a,b in zip(cursor,cursor[1:]))
assert [int(r['approved_mw']) for r in ercot[-3:]]==[9456]*3
assert [int(r['actual_mw']) for r in ercot[-2:]]==[4132,5115]

pa=read('pa_tracker_summary')
assert [sum(int(r[k]) for r in pa) for k in ('事项记录','Issued','Pending','Not Yet Submitted','On Hold')]==[75,40,12,22,1]
pa_records=read('pa_tracker_permits')
assert len(pa_records)==75
from collections import Counter
duplicates=Counter(tuple(row.values()) for row in pa_records if not row['eFactsAuthID'] and row['Status']=='Not Yet Submitted')
assert sum(count-1 for count in duplicates.values())==6
pjm=next(row for row in read('other_states') if 'Little Blue Solar' in row['辖区'])
assert pjm['事件日']=='未核' and '11月10日披露' in pjm['动作']
states=read('50州',BASE/'data')
assert len(states)==len({r['州缩写'] for r in states})==50
e={r['事件ID']:r for r in read('事件',BASE/'data')}
for r in states:
    for number in re.findall(r'\b(?:E|W|I)\d{2}\b',r['核查结果']):
        assert number in e and e[number]['州']==r['州缩写'], (number,r['州缩写'])
source_list=read('source_index')
keys={r['来源ID'] for r in source_list}
assert len(source_list)==len(keys)
for r in cap.values():
    assert set(r['来源ID'].split())<=keys, r
for r in e.values():
    assert set(r['来源ID'].split())<=keys, r

xlsx=OUTPUT_XLSX
wb=load_workbook(xlsx)
assert all(s.sheet_view.zoomScale==100 and s.sheet_view.showGridLines is False for s in wb)
assert wb['得州发电容量']['C2'].data_type=='e'
assert wb['得州许可区间']['I2'].data_type=='f'
with ZipFile(xlsx) as z:
    assert z.testzip() is None
    ns={'c':'http://schemas.openxmlformats.org/drawingml/2006/chart',
        'xdr':'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing'}
    ns['a']='http://schemas.openxmlformats.org/drawingml/2006/main'
    watermark=wb['水务快照R3']
    for cells in watermark.iter_rows(min_row=2,values_only=True):
        assert (cells[7],cells[9],cells[10])==('SUSPENDED','ACTIVE','#N/A')
    drawings=[n for n in z.namelist() if re.fullmatch(r'xl/drawings/drawing\d+.xml',n)]
    charts=[n for n in z.namelist() if re.fullmatch(r'xl/charts/chart\d+.xml',n)]
    assert len(drawings)==len(charts)==3
    for n in drawings:
        ext=etree.fromstring(z.read(n)).find('.//xdr:ext',ns)
        assert (ext.get('cx'),ext.get('cy'))==('4320000','2880000')
    for n in charts:
        node=etree.fromstring(z.read(n))
        refs=node.xpath('//c:ser//c:f/text()',namespaces=ns)
        assert len({f.split('!')[0] for f in refs})==1
        assert node.xpath('//c:majorTickMark/@val',namespaces=ns)==['out','out']
        if n.endswith('/chart1.xml'):
            spacer=node.xpath('(//c:ser)[1]/c:spPr',namespaces=ns)[0]
            assert spacer.xpath('./a:noFill|./a:ln/a:noFill',namespaces=ns)
            assert not spacer.xpath('.//a:solidFill',namespaces=ns)
            assert not node.xpath('//c:legend',namespaces=ns)
        else:
            for labels in node.xpath('//c:dLbls | //c:dLbl',namespaces=ns):
                for flag in ('showCatName','showSerName','showLegendKey','showPercent','showBubbleSize'):
                    assert labels.xpath(f'./c:{flag}/@val',namespaces=ns)==['0']
            if n.endswith('/chart3.xml'):
                assert node.xpath('//c:dateAx/c:majorUnit/@val',namespaces=ns)==['3']
                assert node.xpath('//c:dLbl/c:idx/@val',namespaces=ns)==['21','21']
                assert node.xpath('//c:dLbls/c:showVal/@val',namespaces=ns)==['0','0']
                assert node.xpath('//c:dLbl/c:showVal/@val',namespaces=ns)==['1','1']
        for series in node.xpath('//c:ser',namespaces=ns):
            cats=series.xpath('./c:cat//c:pt/c:v/text()',namespaces=ns)
            assert cats and len(cats)==len(set(cats))
            assert series.xpath('./c:tx//c:strCache//c:v/text()',namespaces=ns)
svg=html.fromstring((OUT/f'{STEM}.html').read_text())
assert svg.xpath('//article/@id')==['projects','capacity','energization']
assert len(svg.xpath('//button[@data-action="data"]'))==3
assert INTERVAL_NOTE in svg.xpath('//article[@id="projects"]/svg//text/text()')
assert PA_NOTE in svg.text_content()
print(f'R3.1 PASS: 50 states, {len(e)} event entries, {len(wb.sheetnames)} sheets, '
      '3 editable charts, 17 snapshot IDs, 22 ERCOT months and 75 PA tracker records.')
