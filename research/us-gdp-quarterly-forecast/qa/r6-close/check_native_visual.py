"""Extract chart-only PDF text at actual positions, with proof of horizontal rendered dates."""
from pathlib import Path
import re
import sys
import fitz
import openpyxl

xlsx,pdf=map(Path,sys.argv[1:])
doc=fitz.open(pdf)
wb=openpyxl.load_workbook(xlsx,read_only=False)
assert len(wb.sheetnames)==len(doc)==96
blue=0x003296
for i,name in enumerate(wb.sheetnames):
    charts=wb[name]._charts
    if not charts:
        continue
    chart=charts[0]
    title=''.join(r.t for par in chart.title.tx.rich.p[:1] for r in par.r)
    norm=lambda s: re.sub(r'\s+','',s)
    page=doc[i]
    blocks=page.get_text('blocks')
    titleblock=next(b for b in blocks if norm(title) in norm(b[4]))
    center=(titleblock[0]+titleblock[2])/2
    clip=fitz.Rect(center-185,titleblock[1]-4,center+185,titleblock[1]+250)
    lines=[]
    for b in page.get_text('dict',clip=clip)['blocks']:
        for l in b.get('lines',[]):
            spans=l['spans']
            t=''.join(s['text'] for s in spans)
            if t.strip():
                lines.append((t,l['bbox'],l['dir'],{s['color'] for s in spans}))
    evidence=[t for t,_,_,colors in lines
              if re.search(r'pp|%|万亿美元|十亿美元|2017|=100|百分点',t)
              and colors=={blue}]
    assert evidence,(name,lines)
    if name in {'G03','G03b'}:
        assert any('pp' in t for t in evidence) and any('GDP' in t and '%' in t for t in evidence),evidence
    if name in {'G13a','G13b'}:
        assert any('左轴' in t and '%' in t for t in evidence) and any('右轴' in t and 'pp' in t for t in evidence),evidence
    if name=='G13e':
        text=norm(''.join(evidence))
        for term in ('名义财富','万亿美元','全年实际','消费变化','十亿美元','2017','额外变化'):
            assert term in text,(term,text)
    if name in {'G03','G02','G07c','G09a'}:
        ticklabels=[t for t,_,direction,_ in lines if re.fullmatch(r'20[2-3]\d',t.strip()) and direction==(1.,0.)]
        assert len(ticklabels)>=4,(name,ticklabels,lines)
        assert not any(re.fullmatch(r'\d',t.strip()) for t,_,_,_ in lines),name
    print(name,i+1,'visible unit:', ' / '.join(evidence))
    for t,b,d,c in lines:
        print(round(b[0],1),round(b[1],1),round(b[2],1),round(b[3],1),d,','.join(f'{v:06X}' for v in c),t)
