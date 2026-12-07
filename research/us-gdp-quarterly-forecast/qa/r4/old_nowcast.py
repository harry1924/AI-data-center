"""Independently recover the R3 anchor and derive signed spending contribution changes."""
from csv import DictReader
from math import fsum,isclose
from pathlib import Path
import io
import subprocess
import sys

ROOT=Path(sys.argv[1]).resolve()
REV='6dbdfd10f6b0a4a6990ef0bec69ad70bf9996b26'

def old(name):
    rel=f'research/{ROOT.name}/data/{name}'
    blob=subprocess.check_output(['git','-C',str(ROOT),'show',f'{REV}:{rel}'])
    return list(DictReader(io.StringIO(blob.decode('utf-8-sig'))))

q2,q3=[next(r for r in old('raw/nipa_through_2026q3.csv') if r['quarter']==q)
       for q in ('2026Q2','2026Q3')]
q4inputs={r['component']:float(r['growth_saar_pct']) for r in old('nowcast.csv')}
q4old=next(r for r in old('quarterly.csv') if r['scenario']=='base' and r['quarter']=='2026Q4')
prices={k:float(q3[k+'_nominal_bn'])/float(q3[k+'_real_bn']) for k in q4inputs if k!='inventory'}
# An annualized one-percent shorthand inventory input translates into
# 1/400 of preceding nominal GDP in additional same-price inventory investment.
v=float(q3['gdp_nominal_bn'])
amounts={}
for k in q4inputs:
    if k=='inventory':
        amounts[k]=v*q4inputs[k]/400
    else:
        amounts[k]=prices[k]*float(q3[k+'_real_bn'])*((1+q4inputs[k]/100)**.25-1)
        if k=='imports':
            amounts[k]*=-1
reasoning_total=fsum(amounts.values())
r=1+reasoning_total/v
q4g=100*(r**4-1)
m=100*fsum(r**i for i in range(4))/v
parts={k:x*m for k,x in amounts.items()}
group={'pce_pp':('goods','services'),'fixed_pp':('residential','equipment','structures','ipp'),
       'inventory_pp':('inventory',),'government_pp':('government',),'net_exports_pp':('exports','imports')}
q3g=100*((float(q3['gdp_level_bn'])/float(q2['gdp_level_bn']))**4-1)
max_error=abs(q4g-float(q4old['gdp_qoq_saar_pct']))
assert max_error<1e-10
for key,members in group.items():
    q3p=fsum(float(q3[k+'_pp']) for k in members)
    q4p=fsum(parts[k] for k in members)
    print(key,f'Q3 {q3p:+.9f}; Q4 {q4p:+.9f}; change {q4p-q3p:+.9f}')
    assert abs(q4p-float(q4old[key]))<1e-10
print('Q3 quarter level growth',q3g,'Q4 independently calculated',q4g,'drop',q4g-q3g,
      'maximum deviation from pinned Q4 growth',max_error)
