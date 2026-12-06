"""Independently test the frozen zero-stock paths and unchanged R4 input files."""
from csv import DictReader
from math import isclose, fsum
from pathlib import Path
from statistics import mean
import subprocess
import sys

BASE='41916d51036bc74c35d30de7c5fd70c584101ebc'
ROOT=Path(sys.argv[1]).resolve()
DATA=ROOT/'data'

def read(path):
    with path.open(newline='',encoding='utf-8-sig') as f:
        return list(DictReader(f))
def near(a,b,key,tol=1e-8):
    assert isclose(float(a),float(b),abs_tol=tol,rel_tol=1e-11),(key,a,b)
def zero(file,time):
    rows=[r for r in read(DATA/file) if float(r['stock_drop_pct'])==0]
    table={(r['investment_case'],r[time]):r for r in rows}
    assert len(table)==len(rows)
    return table

inputs=zero('ai_stress_inputs.csv','quarter')
quarters=zero('ai_stress_quarterly.csv','quarter')
years=zero('ai_stress_annual.csv','year')
hist={r['quarter']:r for r in read(DATA/'quarterly_ai_bridge.csv') if r['scenario']=='base'}
ordered=['-20','0','25','50','minus10pp','base']
assert len(inputs)==len(quarters)==78 and len(years)==24
pre_q=mean(float(hist[f'2026Q{q}']['ai_real_bn']) for q in range(1,5))
for case in ordered:
    prior_gdp=float(hist['2026Q3']['gdp_level_bn'])
    cumulative=0.
    ordered_q=sorted(q for s,q in quarters if s==case)
    for t,q in enumerate(ordered_q):
        row=quarters[case,q]
        bid=quarters['base',q]
        state,ref=inputs[case,q],inputs['base',q]
        for field in ('wealth_ai_saar_bn','wealth_all_saar_bn','ai_stock_price_vs_base','ai_stock_nominal_gap_bn'):
            near(state[field],ref[field],(case,q,field))
        amount=float(state['ai_real_bn'])
        ratio=amount/float(ref['ai_real_bn'])
        assets=('ai_equipment_bn','ai_structures_bn','ai_ipp_bn')
        near(amount,fsum(float(state[f]) for f in assets),(case,q,'asset bridge'))
        for field in (*assets,'ai_import_bn'):
            near(state[field],float(ref[field])*ratio,(case,q,field))
        expected_wedge=min(t/4,1)*float(state['max_investment_wedge_pct'])
        near(100*(1-ratio),expected_wedge,(case,q,'ramped gap'))
        gdp=float(row['gdp_level_bn'])
        near(row['gdp_qoq_saar_pct'],100*((gdp/prior_gdp)**4-1),(case,q,'SAAR'))
        prior_gdp=gdp
        cumulative+=(gdp-float(bid['gdp_level_bn']))/4
        near(row['cumulative_real_output_diff_bn'],cumulative,(case,q,'cumulative quarter level gap'))
        if q=='2026Q4':
            near(gdp,bid['gdp_level_bn'],(case,q,'shared Q4'))
    def level(year):
        return mean(float(quarters[case,q]['gdp_level_bn'] if (case,q) in quarters else hist[q]['gdp_level_bn'])
                    for q in (f'{year}Q{i}' for i in range(1,5)))
    investment=mean(float(inputs[case,f'2027Q{i}']['ai_real_bn']) for i in range(1,5))
    for y in ('2027','2028','2029'):
        row=years[case,y]
        near(row['ai_real_2027_bn'],investment,(case,y,'real AI annual investment average'))
        near(row['ai_investment_growth_2027_pct'],100*(investment/pre_q-1),(case,y,'investment target'))
        near(row['gdp_calendar_pct'],100*(level(int(y))/level(int(y)-1)-1),(case,y,'GDP calendar growth'))
        near(row['gdp_level_bn'],level(int(y)),(case,y,'average level'))
        near(row['gdp_level_diff_pct'],100*(level(int(y))/float(years['base',y]['gdp_level_bn'])-1),
             (case,y,'average level gap'))
    print(case,years[case,'2027']['ai_investment_growth_2027_pct'],
          years[case,'2027']['gdp_calendar_pct'],years[case,'2028']['gdp_calendar_pct'],
          quarters[case,'2027Q4']['gdp_qoq_saar_pct'],quarters[case,'2028Q1']['gdp_qoq_saar_pct'])
print('2027/2028 -10pp differences',*(years['minus10pp',y]['gdp_growth_diff_pp'] for y in ('2027','2028')))
print('2027 -10pp GDP level gap',years['minus10pp','2027']['gdp_level_diff_bn'])
print('2028 zero-investment-growth GDP average level gap',years['0','2028']['gdp_level_diff_pct'])
repo=Path(subprocess.check_output(['git','-C',ROOT,'rev-parse','--show-toplevel'],text=True).strip())
prefix=DATA.relative_to(repo)
tree=subprocess.check_output(['git','-C',repo,'ls-tree','-r','--name-only',BASE,'--',prefix],text=True).splitlines()
old_csvs=[f for f in tree if f.endswith('.csv')]
assert len(old_csvs)==137,len(old_csvs)
for f in old_csvs:
    original=subprocess.check_output(['git','-C',repo,'show',f'{BASE}:{f}'])
    assert (repo/f).read_bytes()==original,f
print(len(old_csvs),'existing CSVs are identical byte-for-byte to R4.')
