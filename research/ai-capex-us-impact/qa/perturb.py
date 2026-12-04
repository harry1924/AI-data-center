from pathlib import Path
import zipfile, sys
import openpyxl
from lxml import etree
src,dst=map(Path,sys.argv[1:3])
w=openpyxl.load_workbook(src,read_only=True)
target=next(row[1].coordinate for row in w['参数'].iter_rows() if row[0].value=='baseline_ai_2026')
path=f'xl/worksheets/sheet{w.sheetnames.index("参数")+1}.xml'
with zipfile.ZipFile(src) as i,zipfile.ZipFile(dst,'w',compression=zipfile.ZIP_DEFLATED) as out:
    for file in i.namelist():
        raw=i.read(file)
        if file.startswith('xl/worksheets/sheet') and file.endswith('.xml'):
            x=etree.fromstring(raw)
            n={'s':x.nsmap[None]}
            if file==path:
                cells=x.xpath(f'//s:c[@r="{target}"]/s:v',namespaces=n)
                assert len(cells)==1
                assert float(cells[0].text)==400
                cells[0].text='500'
            for cached in x.xpath('.//s:c[s:f]/s:v',namespaces=n):
                cached.getparent().remove(cached)
            raw=etree.tostring(x)
        out.writestr(file,raw)
print('Changed one input, 400 to 500, on scratch copy:',target,path)
