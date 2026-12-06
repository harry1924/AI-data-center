"""Independently recover the new US-only wealth shock inputs, lags, and unchanged files."""
from csv import DictReader
from math import fsum,isclose
from pathlib import Path
from statistics import mean
import json
import subprocess
import sys

ROOT=Path(sys.argv[1]).resolve()
DATA=ROOT/'data'
REVIEWED='2a5410aa7db9c29ab2b5109a7108f8de6b7a9dda'

def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(DictReader(f))

def near(a,b,tag,tol=3e-8):
    assert isclose(float(a),float(b),rel_tol=1e-11,abs_tol=tol),(tag,a,b)

def grouped(name,date):
    rows=read(DATA/name)
    assert {r['scope'] for r in rows}=={'us_listed'},name
    out={(r[date],float(r['price_shock_pct'])):r for r in rows}
    assert len(rows)==len(out)
    return out

def base(name,date):
    return {r[date]:r for r in read(DATA/name) if r['scenario']=='base'}

market=base('ai_wealth_market_scenarios.csv','quarter')
pce_price=base('ai_wealth_paths.csv','quarter')
gdp=base('quarterly.csv','quarter')
annual_gdp=base('annual.csv','year')
w=json.loads((DATA/'wealth_calibration.json').read_text())['center']

def us_end(row):
    return float(row['end_ai_basket_bn'])+float(row['open_other_us_bn'])*(1+float(row['price_other_us_return']))

def us_open(row):
    return fsum(float(row[k]) for k in ('open_ai_basket_bn','open_other_us_bn'))

anchor=market['2027Q1']
opening=us_open(anchor)
closing=us_end(anchor)
foreign=float(anchor['open_foreign_bn'])*(1+float(anchor['price_foreign_return']))
periods=['2026Q4']+[f'{y}Q{i}' for y in range(2027,2030) for i in range(1,5)]
strengths=range(-30,31,5)
print('Opening US stocks',opening,'benchmark end US stocks',closing,'excluded foreign end',foreign)
for strength in (10,20):
    amounts={}; state=[]
    for q in periods[1:]:
        gap=strength*us_end(market[q])/100
        state.append(gap/float(pce_price[q]['pce_price']))
        amounts[q]=w['mpc']*fsum(a*b for a,b in zip(w['weights'],reversed(state)))
    w0=strength*closing/100
    print('Independent expected',strength,'nominal wealth shock',w0,'real stock',w0/float(pce_price['2027Q1']['pce_price']),
          'PCE by year',*[mean(v for q,v in amounts.items() if q.startswith(str(y))) for y in (2027,2028,2029)])
if not (DATA/'wealth_response_us_listed_quarterly.csv').exists():
    print('US-only results not yet serialized.')
    sys.exit(0)
quarterly=grouped('wealth_response_us_listed_quarterly.csv','quarter')
annual=grouped('wealth_response_us_listed_annual.csv','year')
assert set(quarterly)=={(q,s) for q in periods for s in strengths}
assert set(annual)=={(y,s) for y in ('2027','2028','2029') for s in strengths}
for s in strengths:
    stocks=[]
    previous_level=float(gdp['2026Q3']['gdp_level_bn'])
    for t,q in enumerate(periods):
        row=quarterly[q,s]
        base0=quarterly[q,0]
        nominal=0. if t==0 else us_end(market[q])*s/100
        real=nominal/float(pce_price[q]['pce_price'])
        stocks.append(real)
        spending=w['mpc']*fsum(a*b for a,b in zip(w['weights'],reversed(stocks)))
        domestic=spending*w['domestic']
        level=float(row['gdp_level_bn'])
        growth=100*((level/previous_level)**4-1)
        previous_level=level
        for k,v in [('opening_resident_holdings_nominal_bn',opening),
                    ('base_shock_quarter_end_holdings_nominal_bn',closing),
                    ('shock_wealth_change_nominal_bn',closing*s/100),
                    ('shock_wealth_change_real_bn',closing*s/(100*float(pce_price['2027Q1']['pce_price']))),
                    ('current_wealth_change_nominal_bn',nominal),('current_wealth_change_real_bn',real),
                    ('wealth_pce_gross_change_saar_bn',spending),('wealth_pce_domestic_change_saar_bn',domestic),
                    ('wealth_pce_gross_change_this_quarter_bn',spending/4),
                    ('wealth_pce_domestic_change_this_quarter_bn',domestic/4),
                    ('gdp_qoq_saar_pct',growth),('gdp_level_change_bn',level-float(base0['gdp_level_bn'])),
                    ('gdp_growth_change_pp',growth-float(base0['gdp_qoq_saar_pct']))]:
            near(row[k],v,(q,s,k))
        marking=market[q] if t else anchor
        ai_mark=float(marking['end_ai_basket_bn'])*s/100 if t else 0.
        foreign_end=float(marking['open_foreign_bn'])*(1+float(marking['price_foreign_return'])) if t else float(anchor['open_foreign_bn'])
        for k,v in [('current_ai_wealth_change_nominal_bn',ai_mark),
                    ('current_other_us_wealth_change_nominal_bn',nominal-ai_mark),
                    ('current_foreign_wealth_change_nominal_bn',0.),
                    ('foreign_end_holdings_nominal_bn',foreign_end),
                    ('foreign_price_ratio_vs_base',1.),
                    ('us_price_ratio_vs_base',1+s/100 if t else 1.),
                    ('wealth_pce_import_change_saar_bn',spending-domestic)]:
            near(row[k],v,(q,s,k))
        if s==0 or t==0:
            near(level,gdp[q]['gdp_level_bn'],(q,s,'common origin or baseline'))
    prev=mean(float(gdp[f'2026Q{i}']['gdp_level_bn']) for i in range(1,5))
    for year in ('2027','2028','2029'):
        row=annual[year,s]
        bs=annual[year,0]
        part=[quarterly[f'{year}Q{i}',s] for i in range(1,5)]
        level=mean(float(r['gdp_level_bn']) for r in part)
        growth=100*(level/prev-1)
        prev=level
        for key,val in [('gdp_level_bn',level),('gdp_calendar_pct',growth),
                        ('gdp_level_change_bn',level-float(bs['gdp_level_bn'])),
                        ('gdp_growth_change_pp',growth-float(bs['gdp_calendar_pct']))]:
            near(row[key],val,(year,s,key))
        for k in ('gross','domestic'):
            flow=fsum(float(r[f'wealth_pce_{k}_change_this_quarter_bn']) for r in part)
            near(row[f'wealth_pce_{k}_change_bn'],flow,(year,s,k,'calendar flow'))
            assert (flow==0 if not s else flow*s>0)
        near(row['wealth_pce_import_change_bn'],float(row['wealth_pce_gross_change_bn'])-
             float(row['wealth_pce_domestic_change_bn']),(year,s,'annual imported PCE'))
        if not s:
            near(level,annual_gdp[year]['gdp_level_bn'],(year,s,'baseline'))
        if s in (-20,-10,10,20):
            print(year,s,*[row[k] for k in ('shock_wealth_change_nominal_bn','wealth_pce_gross_change_bn',
                                           'wealth_pce_domestic_change_bn','gdp_growth_change_pp')])
print(len(quarterly),'quarterly and',len(annual),'annual US-only records independently matched.')
repo=Path(subprocess.check_output(['git','-C',ROOT,'rev-parse','--show-toplevel'],text=True).strip())
prefix=DATA.relative_to(repo)
tree=subprocess.check_output(['git','-C',repo,'ls-tree','-r','--name-only',REVIEWED,'--',prefix],text=True).splitlines()
original=[f for f in tree if f.endswith('.csv')]
assert len(original)==139,len(original)
for f in original:
    data=subprocess.check_output(['git','-C',repo,'show',f'{REVIEWED}:{f}'])
    assert (repo/f).read_bytes()==data,f
print(len(original),'existing CSVs bytewise identical to accepted R5.')
