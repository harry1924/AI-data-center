"""Verify exporter-visible G13e geometry and G03/G03b statistical identity."""
from pathlib import Path
import re
import sys
import fitz
from openpyxl import load_workbook

def stats(pdf):
    page=pdf[69]
    strokes=page.get_drawings()
    blue=(91,155,213)
    candidates=[v for v in strokes if v['color'] is not None and tuple(round(x*255) for x in v['color'])==blue
                and v['rect'].width<1 and v['rect'].height>18]
    assert len(candidates)==2,[(i['rect'],i['color']) for i in candidates]
    left,right=sorted((i['rect'] for i in candidates),key=lambda r:r.x0)
    assert abs(left.height-right.height)<.1
    labels=[]
    for block in page.get_text('dict')['blocks']:
        labels.extend((''.join(s['text'] for s in line['spans']),line['bbox']) for line in block.get('lines',[]))
    # Embedded picture has native Chart height 8 cm, rendered at 1:1 on this worksheet.
    result=(left.height,left.height*2.54/72,left.height/(8*72/2.54)*100)
    return result,labels,left,right

file,pdfname,basepdf=map(Path,sys.argv[1:4])
wb=load_workbook(file)
d=fitz.open(pdfname)
assert list(wb.sheetnames)[69]=='G13e' and len(d)==len(wb.sheetnames)==96
before,*_=stats(fitz.open(basepdf))
after,labels,left,right=stats(d)
assert after[0]>before[0]*1.45 and after[2]>26,(before,after)
print('Baseline plot: %.3f pt, %.3f cm, %.2f%% of chart'%before)
print('New actual plot: %.3f pt, %.3f cm, %.2f%% of chart'%after)
normal=lambda s:re.sub(r'\s+','',s)
text=normal(''.join(t for t,b in labels if left.x0-65<=b[0] and b[2]<=right.x0+74))
for identity in ['模型条件估计','万亿美元','十亿美元','2017','基准','消费','财富']:
    assert identity in text,(identity,text)
bounds=lambda test:[(t,b) for t,b in labels if test(normal(t)) and b[0]>left.x0-58 and b[2]<right.x0+72]
subtitle=bounds(lambda t:'万亿美元' in t and '十亿美元' in t and '2017' in t)
legend=bounds(lambda t:t in ('名义财富差','2027消费增量','2028消费增量'))
assert len(subtitle)==1 and len(legend)==3,(subtitle,legend)
subtitle_gap=min(b[1] for t,b in legend)-subtitle[0][1][3]
assert subtitle_gap>0,(subtitle_gap,subtitle,legend)
print('G13e actual PDF subtitle to first legend text gap: %.2f pt; all 3 legend texts visible.'%subtitle_gap)
for ident in ('G03','G03b'):
    page=d[wb.sheetnames.index(ident)]
    title=next(t for t in page.get_text('blocks') if 'AI与非AI的' in normal(t[4]) and t[0]>500)
    center=(title[0]+title[2])/2
    clip=fitz.Rect(center-190,title[1]-5,center+190,title[1]+270)
    chart=normal(page.get_text(clip=clip))
    assert 'AI投资净额估计' in chart and 'AI财富估计' in chart,(ident,chart)
    if ident=='G03':
        assert all(y in chart for y in ('2022','2024','2026','2028'))
    else:
        assert '2.92%' in chart and 'GDP增速' in chart
    print(ident,'actual rendered both estimation identities; chart text',chart)
