"""Extract the NIPA vintage dated November 25, 2026 to compact public tables."""
from pathlib import Path
from urllib.request import urlretrieve
import argparse
import csv
import tempfile

ROOT=Path(__file__).resolve().parents[1]
COMPONENTS={
    'goods': ('DGDSRX','DGDSRC','DGDSRY'),
    'services': ('DSERRX','DSERRC','DSERRY'),
    'residential': ('A011RX','A011RC','A011RY'),
    'equipment': ('Y033RX','Y033RC','Y033RY'),
    'structures': ('B009RX','B009RC','A009RY'),
    'ipp': ('Y001RX','Y001RC','Y001RY'),
    'inventory': ('A014RX','A014RC','A014RY'),
    'government': ('A822RX','A822RC','A822RY'),
    'exports': ('A020RX','B020RC','A020RY'),
    'imports': ('A021RX','B021RC','A021RY'),
}
EXTRA={'gdp_level_bn':'A191RX','gdp_nominal_bn':'A191RC','disposable_income_real_bn':'A067RX',
       'disposable_income_nominal_bn':'A067RC','savings_nominal_bn':'A071RC','pdfp_level_bn':'DPCXRX'}
URL='https://apps.bea.gov/national/Release/TXT/NipaDataQ.txt'

def extract(file, output):
    keys={series:f'{name}_{suffix}' for name,codes in COMPONENTS.items()
          for series,suffix in zip(codes,('real_bn','nominal_bn','pp'))}
    keys.update({series:name for name,series in EXTRA.items()})
    q={}
    with Path(file).open(encoding='utf-8-sig') as f:
        for item in csv.DictReader(f):
            series,period,value=item['%SeriesCode'],item['Period'],item['Value']
            if series not in keys or not '1980Q1'<=period<='2026Q3':
                continue
            try: val=float(value.replace(',',''))
            except ValueError: continue
            q.setdefault(period,{})[keys[series]]=val if series.endswith('RY') else val/1000
    with Path(output).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['quarter',*keys.values()],lineterminator='\n')
        w.writeheader()
        for period,v in sorted(q.items()):
            if 'gdp_level_bn' in v:
                w.writerow({'quarter':period,**v})

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if a.input:
        extract(a.input,a.output)
    else:
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'nipa.txt'
            urlretrieve(URL,path)
            extract(path,a.output)
