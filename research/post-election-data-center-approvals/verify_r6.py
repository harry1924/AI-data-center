"""Check R6 date bins, evidence reconciliation, chart references and final workbook geometry."""
import re
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from openpyxl import load_workbook

import build_r6 as r6


def verify():
    records=r6.evidence()
    bins={m:r6.periods(m) for m in ('weekly','monthly')}
    assert [len(bins[m]) for m in bins]==[49,12]
    assert all(sum((b-a).days+1 for a,b in x)==340 for x in bins.values())
    assert all(x[0][0]==r6.START and x[-1][1]==r6.END for x in bins.values())
    assert len(records)==19 and sum(r6.selected(r,'all') for r in records)==17
    base=[r for r in records if r['来源批次']=='R5原11件']
    assert len(base)==11 and sum(r6.selected(r,'all') for r in base)==9
    fermi=[r for r in records if r['档案号'].startswith('181009 /')]
    assert [(r['项目号'],r['关联等级']) for r in fermi]==[('396274','案卷直证'),('405710 / 410402','案卷直证')]
    assert any(r['档案号']=='183234' and r['项目号']=='409633' and '409633' in r['去重键'] for r in records)
    assert len({r['去重键'] for r in records})==len(records)
    for m in ('weekly','monthly','daily'):
        for g,s in [('all',''),('案卷直证','_direct'),('外部交叉','_cross')]:
            rows=r6.summarize(records,m,g)
            totals={('weekly','all'):17,('monthly','all'):17,('daily','all'):11,
                    ('weekly','案卷直证'):12,('monthly','案卷直证'):12,('daily','案卷直证'):8,
                    ('weekly','外部交叉'):5,('monthly','外部交叉'):5,('daily','外部交叉'):3}
            assert sum(r[5] or 0 for r in rows[1:])==totals[m,g]
            assert (r6.DATA/f'{m}{s}.csv').read_text(encoding='utf-8-sig').splitlines()==r6.p.csv_text(rows).splitlines()
            assert all(row[5]!=0 for row in rows[1:])
    annual=r6.summarize(records,'annual_daily','all')
    expected=[['日期',*annual[0][2:]],*[[a,*data] for a,_,*data in annual[1:]]]
    assert len(annual)==341 and annual[1][0]=='2026-01-01' and annual[-1][0]=='2026-12-06'
    assert sum(r[4] or 0 for r in expected[1:])==17 and all(r[4]!=0 for r in expected[1:])
    assert (r6.DATA/'annual_daily.csv').read_text(encoding='utf-8-sig').splitlines()==r6.p.csv_text(expected).splitlines()
    workbook=r6.p.OUT/f'{r6.p.STEM}_R6.xlsx'
    book=load_workbook(workbook)
    assert book.sheetnames[1:4]==['得州全年周度','得州全年月度','得州日度许可']
    assert book['得州全年周度']['B2'].data_type=='e'
    sh=book['年度日底表']
    assert sh.max_row==341 and sh['A2'].value.date()==r6.START and sh['A341'].value.date()==r6.END
    assert sh['E2'].data_type=='e' and sum(c.value for (c,) in sh.iter_rows(min_row=2,min_col=5,max_col=5) if isinstance(c.value,int))==17
    assert any(row[0]=='E46' for row in book['事件'].values)
    for sh in book:
        assert sh.sheet_view.zoomScale==100 and not sh.sheet_view.showGridLines,sh.title
    ns={'c':'http://schemas.openxmlformats.org/drawingml/2006/chart',
        'd':'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing'}
    with ZipFile(workbook) as z:
        charts=[n for n in z.namelist() if re.fullmatch(r'xl/charts/chart\d+.xml',n)]
        drawings=[n for n in z.namelist() if re.fullmatch(r'xl/drawings/drawing\d+.xml',n)]
        assert len(charts)==len(drawings)==8
        for name in drawings:
            ext=ET.fromstring(z.read(name)).find('.//d:oneCellAnchor/d:ext',ns)
            assert (int(ext.get('cx')),int(ext.get('cy')))==(4320000,2880000),name
        for sheet,path in zip(book.sheetnames[1:9],charts):
            root=ET.fromstring(z.read(path))
            ticks=root.findall('.//c:majorTickMark',ns)
            assert len(ticks)==2 and all(e.get('val')=='out' for e in ticks)
            assert all(f.text.split('!')[0].strip("'")==sheet for f in root.findall('.//c:ser//c:f',ns))
            assert not root.findall('.//c:majorGridlines',ns)
    print(f'340 days, 49 weeks, 12 months; 17 verified (R5 9 unchanged); 8 native 12×8 cm charts, {len(book.sheetnames)} sheets.')


if __name__=='__main__':
    verify()
