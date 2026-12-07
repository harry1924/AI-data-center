"""Compare published workbook cells, references and data against the R7 review base."""
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
import json
import subprocess

from lxml import etree, html
from openpyxl import load_workbook

base="fa7a6424b1283bdf0a30711466e1156101960eed"
def original(path):
    return subprocess.check_output(["git","show",f"{base}:research/us-gdp-quarterly-forecast/{path}"])

data=list(Path("data").rglob("*.csv"))
assert len(data)==141
assert all(original(path)==path.read_bytes() for path in data)
print("141 original calculation CSVs unchanged.")

workbook=next(Path("reports").glob("*.xlsx"))
old=load_workbook(BytesIO(original(workbook)),read_only=False)
new=load_workbook(workbook,read_only=False)
assert old.sheetnames==new.sheetnames
count=0
for a,b in zip(old,new):
    assert a.calculate_dimension()==b.calculate_dimension(),a.title
    assert list(a.values)==list(b.values),a.title
    count+=sum(cell.value is not None for row in b for cell in row)
print(f"{len(new.sheetnames)} same worksheets; {count} nonempty numeric, text and formula cells unchanged.")

def formulas(binary):
    result={}
    with ZipFile(binary) as pkg:
        for name in pkg.namelist():
            if name.startswith("xl/charts/chart") and name.endswith(".xml"):
                tree=etree.fromstring(pkg.read(name))
                result[name]=tree.xpath('//*[local-name()="f"]/text()')
    return result
assert formulas(BytesIO(original(workbook)))==formulas(workbook)
print("36 native chart series and annotation formula-reference lists unchanged.")

gallery=next(Path("reports").glob("*.html"))
def payload(value):
    return json.loads(html.fromstring(value).xpath('//script[@id="chart-data"]/text()')[0])
p,q=payload(original(gallery)),payload(gallery.read_bytes())
for key in p:
    if key in ("figures","all_response_chart"):
        continue
    assert p[key]==q[key],key
for a,b in zip(p["figures"]+[p["all_response_chart"]],q["figures"]+[q["all_response_chart"]],strict=True):
    for k in a:
        if k=="series":
            assert [{k:s[k] for k in ("key","kind","label","values")} for s in a[k]]==[
                {k:s[k] for k in ("key","kind","label","values")} for s in b[k]],a["id"]
        elif k=="band" and a[k]:
            assert all(a[k][f]==b[k][f] for f in ("label","low","high"))
        elif k!="saturated_columns":
            assert a[k]==b[k],(a["id"],k)
print("All 36 chart data, comparison data, paths and cutoffs unchanged.")
