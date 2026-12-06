"""Validate the saved native R5 objects and daily evidence against chart inputs."""
from datetime import date
from pathlib import Path
from zipfile import ZipFile
import re
from xml.etree import ElementTree as ET

from openpyxl import load_workbook

import build_r5 as r5


def verify():
    evidence=r5.evidence()
    figures=r5.figures(evidence)
    observed={r[0]:r[4] for r in figures[0].data if r[4] is not None}
    assert observed=={f'2026-11-{day}':v for day,v in [(16,3),(17,1),(18,1),(19,1),(20,2),(23,1)]}
    assert len(evidence)==12 and sum(observed.values())==9
    assert all(r[3].startswith(('185376','185685')) for r in evidence[1:] if r[4] not in r5.GROUPS)
    assert sum(r[5]=='案卷直证' for r in evidence[1:])==6
    for f in figures:
        expected=r5.prior.csv_text(r5.chart_table(f)).splitlines()
        assert (r5.DATA/f'chart_{f.key}.csv').read_text(encoding='utf-8-sig').splitlines()==expected
    workbook=r5.prior.OUT/f'{r5.prior.STEM}_R5.xlsx'
    book=load_workbook(workbook)
    assert book.sheetnames[1:7]==[f.sheet for f in figures]
    for s in book:
        assert s.sheet_view.zoomScale==100 and not s.sheet_view.showGridLines, s.title
    assert book[figures[0].sheet]['B2'].data_type=='e'
    assert any(row[0]=='E46' for row in book['事件'].values)
    ns={'c':'http://schemas.openxmlformats.org/drawingml/2006/chart',
        'd':'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing',
        'm':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    with ZipFile(workbook) as z:
        drawings=[n for n in z.namelist() if re.fullmatch(r'xl/drawings/drawing\d+.xml',n)]
        charts=[n for n in z.namelist() if re.fullmatch(r'xl/charts/chart\d+.xml',n)]
        assert len(drawings)==len(charts)==6
        for name in drawings:
            ext=ET.fromstring(z.read(name)).find('.//d:oneCellAnchor/d:ext',ns)
            assert (int(ext.get('cx')),int(ext.get('cy')))==(4320000,2880000),name
        for f,name in zip(figures,charts):
            xml=ET.fromstring(z.read(name))
            assert len(xml.findall('.//c:majorTickMark',ns))==2
            assert all(e.get('val')=='out' for e in xml.findall('.//c:majorTickMark',ns)),name
            assert not xml.findall('.//c:majorGridlines',ns)
            assert all(formula.text.split('!')[0].strip("'")==f.sheet for formula in xml.findall('.//c:ser//c:f',ns))
            units=xml.findall('.//c:dispUnits/c:custUnit',ns)
            if f.key!='projects':
                assert len(units)==1 and float(units[0].get('val'))==1
            else:
                assert not units
            print(f'{f.key}: 12×8 cm; same-sheet chart ranges and outward ticks')
        for name in [n for n in z.namelist() if re.fullmatch(r'xl/worksheets/sheet\d+.xml',n)]:
            view=ET.fromstring(z.read(name)).find('.//m:sheetView',ns)
            assert view.get('zoomScale')=='100' and view.get('showGridLines')=='0',name
    print(f'{len(book.sheetnames)} worksheets, explicit zoom 100% and no gridlines, six native chart objects.')


if __name__=='__main__':
    verify()
