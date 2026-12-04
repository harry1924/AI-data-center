"""Rebuild three input variants in scratch roots and verify outputs and exhibits."""
import concurrent.futures
import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import openpyxl

root=Path(sys.argv[1]).resolve()
scratch=Path(sys.argv[2]).resolve()
variants={
    'base500': [('baseline_ai_2026',500)],
    'mpc_double': [('mpc_wealth',[.024,.054])],
    'equipment25': [('domestic_va',None)],
}

def digest(experiment):
    directory=scratch/experiment
    directory.mkdir(parents=True,exist_ok=False)
    shutil.copytree(root/'data',directory/'data',ignore=shutil.ignore_patterns('*.zip','*.pdf','*.html','raw_sha256.txt','sec_companyfacts','sec_submissions','local_raw','cycle_raw'))
    # Historic source HTML is unused by model.py. Chart histories live in CSV.
    f=directory/'data/parameters/core.json'
    p=json.loads(f.read_text())
    for key,v in variants[experiment]:
        if v is None:
            p[key][1]=.25
        else:
            p[key]=v
    f.write_text(json.dumps(p,ensure_ascii=False,indent=2))
    subprocess.run([sys.executable,str(root/'model.py'),'--root',str(directory)],check=True)
    return directory

def rows(d,file):
    with (d/'data'/file).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

def selected(d, scenario, chart):
    def find(fname, **filters):
        return next(r for r in rows(d,fname) if all(r[k]==v for k,v in filters.items()))
    html=next(d.glob('*图集.html')).read_text()
    article=re.search(f'<article id="{chart}".*?</article>',html,re.S).group()
    q=find('quarterly.csv',scenario=scenario,policy='fixed',quarter='2027Q1')
    a=find('annual.csv',scenario=scenario,policy='fixed',year='2027')
    t=next(r for r in rows(d,'thresholds.csv') if r['policy']=='fixed'
            and r['target_type']=='low' and float(r['stock_drop'])==.2 and float(r['spread_bp'])==75)
    peak=find('peaks.csv',scenario=scenario,policy='fixed')
    wb=openpyxl.load_workbook(next(d.glob('*底稿.xlsx')),read_only=True,data_only=True)
    layout=list(wb[chart].values)
    wb.close()
    return [float(q['gdp_gap']),float(a['gdp_growth_pp']),float(t['investment_gap']),
            float(peak['gdp_level_pct_peak']),re.search(r'<svg.*?</svg>',article,re.S).group(),layout]

if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for name,directory in zip(variants,pool.map(digest,variants)):
            sc,ch={'base500':('rate_recover','F04d'),'mpc_double':('finance','F13a'),
                   'equipment25':('std_recover','F14a')}[name]
            before=selected(root,sc,ch)
            after=selected(directory,sc,ch)
            for i in (0,1,3,4,5):
                assert before[i]!=after[i],(name,i)
            if name!='base500':
                assert before[2]!=after[2],name
            assert before[5][2:]!=after[5][2:],name
            print(name,'quarterly, annual, threshold, peak',before[:4],'→',after[:4],
                  'Excel exhibit and HTML SVG updated','PASS')
