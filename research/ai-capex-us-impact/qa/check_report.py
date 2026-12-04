import csv,re,sys
from pathlib import Path
from docx import Document
p=Path(sys.argv[1])
name='AI_CAPEX_美国经济影响_'
r=(p/(name+'研究报告.md')).read_text()
def rows(f):
    return list(csv.DictReader((p/'data'/f).open(encoding='utf-8-sig')))
scenarios={x['中文名']:x['scenario'] for x in rows('parameters/scenarios.csv')}
a={(x['scenario'],x['policy'],x['year']):x for x in rows('annual.csv')}
body=r.split('## 一')[1].split('## 主要结果表')[0]
body_count=sum(line.startswith('**') for line in body.splitlines())
assert 9<=body_count<=15
subsections=sum(line.startswith('### ') for line in body.splitlines())
assert subsections==8
abstract=r.split('## 摘要')[1].split('## 一')[0]
lengths=[len(re.sub(r'\s+|\*','',t)) for t in abstract.splitlines() if t.startswith('**')]
print('Abstract paragraph character counts:', lengths, 'within 125–129:', all(125<=n<=129 for n in lengths))
doc=Document(p/(name+'可编辑内容稿.docx'))
print('Main report section count:', len(re.findall(r'^## [一二三四] ',r,re.M)),subsections,'body headings,',body_count,'body paragraphs')
print('Word content draft opened:',len(doc.paragraphs),'paragraphs,',len(doc.tables),'editable tables')
rounding_tests=[]
for line in r.splitlines():
    if line.startswith('| ') and len(line.split('|'))==9:
        s,which,*rest=map(str.strip,line.split('|')[1:-1])
        if s not in scenarios:
            continue
        rest=[t.split(' / ') for t in rest]
        for i,key in enumerate(('gdp_gap','gdp_level_pct','gdp_growth_pp','pce_gap','jobs_k')):
            for j,year in enumerate((2027,2028,2029)):
                row=a[(scenarios[s],{'固定':'fixed','响应':'response'}[which],str(year))]
                out=float(rest[i][j])
                raw=float(row[key])
                tolerance=.050001 if i in (0,3,4) else .005001
                assert abs(raw-out)<tolerance, (s,which,year,key,raw,out)
                rounding_tests.append((s,which,year,key))
print('Annual report table round-trip points:',len(rounding_tests))
assert len(rounding_tests)>=450
