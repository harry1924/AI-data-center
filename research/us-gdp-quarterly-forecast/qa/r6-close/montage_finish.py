"""Crop actual LibreOffice and PNG results to comparable page-size figures."""
from pathlib import Path
import re
import io
import sys
from zipfile import ZipFile
import fitz
from PIL import Image, ImageDraw
import openpyxl

xlsx,pdf,archive,out=map(Path,sys.argv[1:5])
out.mkdir(parents=True,exist_ok=True)
d=fitz.open(pdf)
w=openpyxl.load_workbook(xlsx)
assert len(d)==len(w.sheetnames),(len(d),len(w.sheetnames))
with ZipFile(archive) as z:
    names={}
    for filename in z.namelist():
        label=filename.split(' ',1)[0]
        if label=='G13c' and label in names:
            label='G13d'
        assert label not in names
        names[label]=filename
    assert {s.title for s in w if s._charts}==set(names)
    grid=None
    for idx,(name,file) in enumerate(names.items()):
        chart=w[name]._charts[0]
        title=''.join(r.t for par in chart.title.tx.rich.p[:1] for r in par.r)
        target=re.sub(r'\s+','',title.splitlines()[0])
        page=d[w.sheetnames.index(name)]
        chartbox=None
        for block in page.get_text('blocks'):
            t=re.sub(r'\s+','',block[4])
            if target in t:
                chartbox=block
                break
        if chartbox is None:
            text=[(line[0],line[1],line[4]) for line in page.get_text('blocks') if 'GDP' in line[4] or '股' in line[4]]
            raise ValueError((name,title,text[:15]))
        center=(chartbox[0]+chartbox[2])/2
        rect=fitz.Rect(center-181,chartbox[1]-9,center+181,chartbox[1]+228)
        pix=page.get_pixmap(clip=rect,matrix=fitz.Matrix(1.33,1.33),alpha=False)
        native=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
        native.save(out/f'{name}-calc.png')
        native.thumbnail((490,322))
        svg=Image.open(io.BytesIO(z.read(file))).convert('RGB'); svg.thumbnail((490,322))
        i=idx%6
        if i==0:
            grid=Image.new('RGB',(1000,345*min(6,len(names)-idx)),'white')
            draw=ImageDraw.Draw(grid)
        draw.text((8,i*345+4),f'{name} HTML PNG',fill='black')
        draw.text((508,i*345+4),f'{name} LibreOffice',fill='black')
        grid.paste(svg,(4,i*345+18)); grid.paste(native,(504,i*345+18))
        if i==5 or idx==len(names)-1:
            grid.save(out/f'compare-{idx//6+1}.png')
        print(name,w.sheetnames.index(name)+1,title)
print(len(d),'PDF pages and',len(names),'chart pairs')
