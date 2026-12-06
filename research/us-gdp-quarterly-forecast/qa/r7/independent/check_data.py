"""R7 numerical freeze: all prior tracked input/outputs, worksheet formulas and chart observations."""
import io
import json
import re
import sys
from hashlib import sha256
from pathlib import Path
from subprocess import check_output
from zipfile import ZipFile
from xml.etree import ElementTree as ET

REF='fa7a6424b1283bdf0a30711466e1156101960eed'
root=Path.cwd()
repo=Path(check_output(['git','rev-parse','--show-toplevel'],text=True).strip())
prefix=root.relative_to(repo).as_posix()
def original(path):
    return check_output(['git','show',f'{REF}:{prefix}/{Path(path).as_posix()}'])

csv=[name.removeprefix(prefix+'/') for name in
     check_output(['git','ls-tree','-r','--full-tree','--name-only',REF,prefix+'/data'],text=True).splitlines() if name.endswith('.csv')]
assert len(csv)==141,len(csv)
for path in csv:
    assert original(path)==Path(path).read_bytes(),path
print('141 baseline calculation and input CSVs byte unchanged.')

html,xlsx,archive=(next(Path('reports').glob('*.'+ext)) for ext in ('html','xlsx','zip'))
def payload(buf):
    return json.loads(re.search(br'<script id="chart-data" type="application/json">(.*?)</script>',buf,re.S).group(1))
def freeze(o):
    """Keep semantic/quantitative roles; ignore encoding attributes that R7 may edit."""
    keys={'color','opacity','dash','marker','stroke','line_style','fill_opacity','stroke_dasharray','pattern'}
    if isinstance(o,dict):
        return {key:freeze(value) for key,value in o.items() if key not in keys}
    if isinstance(o,list):
        return [freeze(value) for value in o]
    return o
before,after=payload(original(html)),payload(html.read_bytes())
assert [r['id'] for r in before['figures']]==[r['id'] for r in after['figures']]
print(len(after['figures']),'HTML chart IDs and order unchanged; alternate G13c preserved.')
for a,b in zip(before['figures']+[before['all_response_chart']],after['figures']+[after['all_response_chart']]):
    assert a['labels']==b['labels'] and a['states']==b['states']
    assert [(s['key'],s['values'],s['label']) for s in a['series']]==[(s['key'],s['values'],s['label']) for s in b['series']],a['id']
    if a.get('band'):
        assert freeze(a['band'])==freeze(b['band']),(a['id'],a['band'],b['band'])
    assert a['unit']==b['unit'] and a['numeric_domain']==b['numeric_domain']
before.pop('figures');after.pop('figures');before.pop('all_response_chart');after.pop('all_response_chart')
assert before==after
print('All HTML observations, legend labels, axis domains, forecast states, error bounds and interactive value tables unchanged.')

S='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
C='{http://schemas.openxmlformats.org/drawingml/2006/chart}'
def selected_sheet_cells(doc):
    return [(node.get('r'),node.get('t','n'),node.findtext(S+'f'),node.findtext(S+'v')) for node in doc.iter(S+'c')
            if node.find(S+'f') is not None or (node.get('t','n') in {'n','b','e'} and node.find(S+'v') is not None)]
def chart_values(doc):
    refs={'f','numCache','strCache','numLit','strLit'}
    return [ET.tostring(node,encoding='unicode') for node in doc.iter() if node.tag in {C+t for t in refs}]
with ZipFile(io.BytesIO(original(xlsx))) as a,ZipFile(xlsx) as b:
    sa={n for n in a.namelist() if re.fullmatch(r'xl/worksheets/sheet\d+\.xml',n)}
    assert sa=={n for n in b.namelist() if re.fullmatch(r'xl/worksheets/sheet\d+\.xml',n)}
    count=0
    for node in sorted(sa):
        orig,revised=map(ET.fromstring,(a.read(node),b.read(node)))
        cells=selected_sheet_cells(orig)
        assert cells==selected_sheet_cells(revised),node
        count+=len(cells)
    print(count,'numerical/formula/error workbook cells preserved, with cached values across',len(sa),'worksheets.')
    ca={n for n in a.namelist() if re.fullmatch(r'xl/charts/chart\d+\.xml',n)}
    assert ca=={n for n in b.namelist() if re.fullmatch(r'xl/charts/chart\d+\.xml',n)}
    for node in sorted(ca):
        orig,revised=map(ET.fromstring,(a.read(node),b.read(node)))
        assert chart_values(orig)==chart_values(revised),node
    print(len(ca),'native chart value references and caches unchanged.')
with ZipFile(io.BytesIO(original(archive))) as a,ZipFile(archive) as b:
    assert a.namelist()==b.namelist() and len(b.namelist())==36
    print('36 unchanged archive names and positions;',sum(a.read(n)!=b.read(n) for n in b.namelist()),'changed image bytes.')
for path in (html,xlsx,archive):
    print(sha256(path.read_bytes()).hexdigest(),path)
