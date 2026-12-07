"""Confirm the visual-only scope against the exact independent review baseline."""
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from subprocess import check_output
from zipfile import ZipFile
from openpyxl import load_workbook

REF='8de305e9fe87eae20f4ed5655565f0047b92f517'
project=Path.cwd()
repo=Path(check_output(['git','rev-parse','--show-toplevel'],text=True).strip())
prefix=project.relative_to(repo).as_posix()
def original(path):
    return check_output(['git','show',f'{REF}:{prefix}/{Path(path).as_posix()}'])
names=check_output(['git','ls-tree','-r','--full-tree','--name-only',REF,prefix+'/data'],text=True).splitlines()
csvfiles=[n.removeprefix(prefix+'/') for n in names if n.endswith('.csv')]
assert len(csvfiles)==141
for name in csvfiles:
    assert Path(name).read_bytes()==original(name),name
print('141 calculation CSV blobs unchanged against',REF)

html,excel,images=(next((project/'reports').glob('*.'+ext)).relative_to(project) for ext in ('html','xlsx','zip'))
def payload(buf):
    return json.loads(re.search(br'<script id="chart-data" type="application/json">(.*?)</script>',buf,re.S).group(1))
old,new=payload(original(html)),payload(html.read_bytes())
oldfig,newfig=([i for i in a['figures'] if i['id']=='G13e'][0] for a in (old,new))
assert oldfig['labels']==newfig['labels']
assert [(s['key'],s['values'],s['color']) for s in oldfig['series']]==[(s['key'],s['values'],s['color']) for s in newfig['series']]
for book in (old,new):
    book['figures']=[i for i in book['figures'] if i['id']!='G13e']
assert old==new
print('All HTML payload except G13e presentation frozen. G13e exact X and Y, color and series keys frozen.')

with ZipFile(io.BytesIO(original(images))) as a, ZipFile(images) as b:
    assert a.namelist()==b.namelist()
    changed=[n for n in a.namelist() if a.read(n)!=b.read(n)]
    assert len(changed)==1 and changed[0].startswith('G13e '),changed
print('PNG files: only G13e changed, rest byte identical.')

with ZipFile(io.BytesIO(original(excel))) as a, ZipFile(excel) as b:
    assert set(a.namelist())==set(b.namelist())
    changed=[n for n in a.namelist() if a.read(n)!=b.read(n)]
    for n in changed:
        if re.fullmatch(r'xl/charts/chart\d+\.xml',n):
            raw=b.read(n).decode()
            matching=[text for text in ('AI与非AI的季度增长贡献','AI与非AI的年度增长贡献','美股财富与消费') if text in raw]
            assert matching,(n,raw[:200])
            print(n,matching[0])
        else:
            assert n=='xl/sharedStrings.xml' or bool(re.fullmatch(r'xl/worksheets/sheet\d+\.xml',n)),n
    assert sum('/charts/' in n for n in changed)==3,changed
    print('Changed XLSX XML:',changed)
    previous=load_workbook(io.BytesIO(original(excel)),read_only=True)
    revised=load_workbook(excel,read_only=True)
    assert previous.sheetnames==revised.sheetnames
    for n in changed:
        m=re.fullmatch(r'xl/worksheets/sheet(\d+)\.xml',n)
        if not m:
            continue
        sheet=previous.sheetnames[int(m[1])-1]
        if sheet not in {'G03','G03b','G13e'}:
            assert list(previous[sheet].values)==list(revised[sheet].values),sheet
    print('All other native chart source worksheet cells remain equal after shared-string index changes.')
f=Path('reports/chart_series_styles.csv')
old_style=list(csv.reader(io.StringIO(original(f).decode())))
new_style=list(csv.reader(f.open()))
assert len(old_style)==len(new_style)
assert new_style[0][-1]=='native_label_if_abbreviated'
assert all(not row[-1] or row[0] in {'G03','G03b','G13e'} for row in new_style[1:])
for before,after in zip(old_style,new_style):
    assert before==after[:-1],(before,after)
assert sum(row[-1] in ('AI投资净额估计','AI财富估计') for row in new_style if row[0] in ('G03','G03b'))==4
print('Style manifest original 6 columns unchanged. Native label metadata limited to three affected charts.')
for path in (html,excel,images):
    print(sha256(path.read_bytes()).hexdigest(),path)
