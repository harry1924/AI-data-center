"""Independent audit of signed equity market counterfactuals and history channels."""
from csv import DictReader
import json
from math import fsum, isclose
from pathlib import Path
from statistics import mean
import sys


def rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(DictReader(f))


def near(a,b,tag,tol=2e-8):
    assert isclose(float(a),float(b),abs_tol=tol,rel_tol=1e-11),(tag,a,b)


p=Path(sys.argv[1])
d=p/'data'
scope=sys.argv[2] if len(sys.argv)>2 else 'ai_basket'
def end_value(quarter):
    r=market[quarter]
    total=float(r['end_ai_basket_bn'])
    if scope=='all_listed':
        total+=fsum(float(r[f'open_{k}_bn'])*(1+float(r[f'price_{k}_return']))
                    for k in ('other_us','foreign'))
    return total
def opening_value(quarter):
    keys=('ai_basket',) if scope=='ai_basket' else ('ai_basket','other_us','foreign')
    return fsum(float(market[quarter][f'open_{k}_bn']) for k in keys)

wealth={(r['quarter'],r['scenario']):r for r in rows(d/'ai_wealth_paths.csv')}
market={r['quarter']:r for r in rows(d/'ai_wealth_market_scenarios.csv') if r['scenario']=='base'}
q0={r['quarter']:float(r['gdp_level_bn']) for r in rows(d/'quarterly.csv') if r['scenario']=='base'}
a0={(r['year'],r['scenario']):r for r in rows(d/'ai_shock_annual.csv')}
cal=json.loads((d/'wealth_calibration.json').read_text())['center']
q={(r['quarter'],float(r['price_shock_pct'])):r for r in rows(d/'wealth_response_quarterly.csv') if r['scope']==scope}
years={(r['year'],float(r['price_shock_pct'])):r for r in rows(d/'wealth_response_annual.csv') if r['scope']==scope}
periods=sorted({k[0] for k in q}); strengths=sorted({k[1] for k in q})
assert periods[0]=='2026Q4' and periods[-1]=='2029Q4' and len(periods)==13
assert set(strengths)==set(range(-30,31,5))
for shock in strengths:
    stock_gaps=[]
    for index,t in enumerate(periods):
        row=q[t,shock]
        flat=q[t,0.]
        base_end=end_value('2027Q1')
        gap=shock*base_end/100
        for f,v in [('opening_resident_holdings_nominal_bn',opening_value('2027Q1')),
                    ('base_shock_quarter_end_holdings_nominal_bn',base_end),
                    ('shock_wealth_change_nominal_bn',gap),
                    ('shock_wealth_change_real_bn',gap/float(wealth['2027Q1','base']['pce_price']))]:
            near(row[f],v,(shock,t,f))
        assert row['scope']==scope
        raw_gap=0. if index==0 else shock*end_value(t)/100
        stock_gaps.append(raw_gap/float(wealth[t,'base']['pce_price']))
        consumption=cal['mpc']*fsum(a*b for a,b in zip(cal['weights'],reversed(stock_gaps)))
        domestic=consumption*cal['domestic']
        previous=q0['2026Q3'] if index==0 else float(q[periods[index-1],shock]['gdp_level_bn'])
        this=float(row['gdp_level_bn'])
        growth=100*((this/previous)**4-1)
        for f,v in [('current_wealth_change_nominal_bn',raw_gap),('current_wealth_change_real_bn',stock_gaps[-1]),
                    ('wealth_pce_gross_change_saar_bn',consumption),
                    ('wealth_pce_domestic_change_saar_bn',domestic),
                    ('wealth_pce_gross_change_this_quarter_bn',consumption/4),
                    ('wealth_pce_domestic_change_this_quarter_bn',domestic/4),
                    ('gdp_qoq_saar_pct',growth),('gdp_level_change_bn',this-float(flat['gdp_level_bn'])),
                    ('gdp_growth_change_pp',growth-float(flat['gdp_qoq_saar_pct']))]:
            near(row[f],v,(shock,t,f))
        if index==0:
            near(this,q0[t],(shock,t,'shared pre-shock GDP level'))
    def yearly(y):
        return mean(float(q[f'{y}Q{i}',shock]['gdp_level_bn']) if (f'{y}Q{i}',shock) in q
                    else q0[f'{y}Q{i}'] for i in range(1,5))
    for year in range(2027,2030):
        row=years[str(year),shock]
        flat=years[str(year),0.]
        level=yearly(year)
        rate=100*(level/yearly(year-1)-1)
        for f,v in [('gdp_level_bn',level),('gdp_calendar_pct',rate),
                    ('gdp_level_change_bn',level-float(flat['gdp_level_bn'])),
                    ('gdp_growth_change_pp',rate-float(flat['gdp_calendar_pct']))]:
            near(row[f],v,(shock,year,f))
        for ch in ('gross','domestic'):
            total=fsum(float(q[f'{year}Q{i}',shock][f'wealth_pce_{ch}_change_this_quarter_bn']) for i in range(1,5))
            near(row[f'wealth_pce_{ch}_change_bn'],total,(shock,year,ch,'calendar flow'))
        if shock==0 or (scope=='ai_basket' and shock==-20):
            ref=a0[str(year),('B' if not shock else 'W')]
            near(row['gdp_calendar_pct'],ref['gdp_calendar_pct'],(year,shock,'old scenario equivalence'))
            near(row['gdp_level_bn'],ref['gdp_level_bn'],(year,shock,'old scenario GDP level'))
        if shock in (10,20):
            inverse=float(years[str(year),-shock]['gdp_growth_change_pp'])
            assert abs(inverse+float(row['gdp_growth_change_pp']))>1e-8,(shock,year,'GDP nonlinear')
            print(year,int(shock),*(row[c] for c in ('shock_wealth_change_nominal_bn','shock_wealth_change_real_bn',
                      'wealth_pce_gross_change_bn','wealth_pce_domestic_change_bn',
                      'gdp_growth_change_pp','gdp_level_change_bn')))
raw={(r['quarter'],r['scenario']):r for r in rows(d/'ai_decomposition.csv')}
bridge={(r['quarter'],r['scenario']):r for r in rows(d/'quarterly_ai_bridge.csv')}
history=rows(d/'wealth_history_comparison.csv')
assert len(history)==64 and len({(r['quarter'],r['scope']) for r in history})==64
for r in history:
    quarter,scope=r['quarter'],r['scope']
    is_ai=scope=='ai_basket'
    assert scope in ('ai_basket','all_listed')
    near(r['price_mark_nominal_bn'], float(r['resident_holdings_nominal_bn'])*float(r['price_return_pct'])/100,
         (quarter,scope,'historical mark'))
    for k,v in [('gdp_contribution_pp',raw[quarter,'base']['ai_wealth_pp' if is_ai else 'wealth_all_pp']),
                ('pce_gross_real_saar_bn',wealth[quarter,'base']['wealth_ai_saar_bn' if is_ai else 'wealth_all_saar_bn']),
                ('pce_domestic_real_saar_bn',float(r['pce_gross_real_saar_bn'])*cal['domestic'])]:
        near(r[k],v,(quarter,scope,k))
    if is_ai:
        near(r['gdp_contribution_pp'],bridge[quarter,'base']['ai_wealth_pp'],(quarter,'G03/G07c equality'))
print(len(q),'quarters and',len(years),'annual records and',len(history),'historical comparison rows verified.')
