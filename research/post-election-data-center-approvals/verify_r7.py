"""Coverage and workbook checks for the released R7 evidence snapshot."""
from openpyxl import load_workbook
from build_r7 import DATA, p, r6


def rows(name):
    return p.read(name,DATA)


main=[r for r in rows('air_decisions') if r6.selected(r,'all')]
assert len(main)==18 and len({r['去重键'] for r in main})==18
for mode,length,total in [('weekly',49,18),('monthly',12,18),('annual_daily',340,18),('daily',11,11)]:
    data=rows(mode)
    assert len(data)==length
    assert sum(int(r['已核合计'] or '0') for r in data)==total
    assert all(r['已核合计']!='0' for r in data)
aws=[r for r in main if r['档案号']=='185226']
assert {(r['项目号'],r['决定日']) for r in aws}=={('414310','2026-09-01'),('414997','2026-11-17')}
recall=rows('recall_test')
assert len(recall)==16 and sum(r['旧筛选命中']=='命中' for r in recall)==5
assert sum(int(r['R6已核动作数']) for r in recall if r['旧筛选命中']=='遗漏')==12
frame=rows('frame_keys')
matrix=rows('coverage_matrix')
assert len(matrix)==12*len(frame)
assert all(r['IMS完整列表页']=='0' and not r['IMS完整结果总数'] for r in matrix)
assert len(rows('titlev_signed'))==8
book=load_workbook(p.OUT/f'{p.STEM}_R7.xlsx')
charts=[c for sh in book for c in sh._charts]
assert len(charts)==8
assert all(sh.sheet_view.zoomScale==100 and not sh.sheet_view.showGridLines for sh in book)
assert all(c.anchor.ext.cx==4320000 and c.anchor.ext.cy==2880000 for c in charts)
for sh in book:
    for c in sh._charts:
        for series in c.series:
            for ref in (getattr(series,t,None) for t in ('cat','val','xVal','yVal')):
                if ref:
                    for kind in ('numRef','strRef'):
                        component=getattr(ref,kind,None)
                        if component:
                            assert component.f.split('!')[0].strip("'")==sh.title
assert book['年度日底表'].max_row==341
print(f'通过：18案，49周／12月／340日，{len(matrix)}个覆盖单元，8份运行许可，8个原生图表。')
