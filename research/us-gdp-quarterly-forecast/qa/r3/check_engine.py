"""Clear only formula caches in a workbook copy, and check an engine's recomputed copy."""
from math import isclose
from pathlib import Path
from zipfile import ZipFile
import sys

from lxml import etree
import openpyxl

NS='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'


def clear(original,target):
    total=0
    with ZipFile(original) as src, ZipFile(target,'w') as dst:
        for item in src.infolist():
            data=src.read(item.filename)
            if item.filename.startswith('xl/worksheets/sheet') and item.filename.endswith('.xml'):
                node=etree.fromstring(data)
                for cell in node.iter(NS+'c'):
                    if cell.find(NS+'f') is not None:
                        for v in cell.findall(NS+'v'):
                            cell.remove(v)
                            total+=1
                data=etree.tostring(node,encoding='UTF-8')
            dst.writestr(item,data)
    assert total>0
    print('Removed formula caches', total)


def check(original,calculated):
    f=openpyxl.load_workbook(original,data_only=False,read_only=True)
    a=openpyxl.load_workbook(original,data_only=True,read_only=True)
    b=openpyxl.load_workbook(calculated,data_only=True,read_only=True)
    errors=[]
    n=0
    nums=0
    expected_na=0
    max_n=0.
    for ws in f:
        x,y=a[ws.title],b[ws.title]
        for frow,arow,brow in zip(ws.rows,x.rows,y.rows):
            for formula,expected,actual in zip(frow,arow,brow):
                if formula.data_type!='f':
                    continue
                n+=1
                p,q=expected.value,actual.value
                if isinstance(p,(float,int)) and isinstance(q,(float,int)):
                    nums+=1
                    max_n=max(max_n,abs(p-q))
                    if not isclose(p,q,rel_tol=1e-12,abs_tol=1e-10):
                        errors.append((ws.title,formula.coordinate,p,q))
                elif expected.data_type=='e' and p=='#N/A':
                    expected_na+=1
                    if p!=q or actual.data_type!='e':
                        errors.append((ws.title,formula.coordinate,p,q))
                elif p!=q:
                    errors.append((ws.title,formula.coordinate,p,q))
    print('Recalculated',n,'formula cells; numeric',nums,'expected #N/A',expected_na,
          'max abs diff',max_n,'failures',len(errors),errors[:12])
    assert not errors


mode,p,q=sys.argv[1:4]
{'clear':clear,'check':check}[mode](Path(p),Path(q))
