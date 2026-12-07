"""Test specification-local reference differences and quoted sensitivity metrics."""
import sys
from itertools import product
from collections import defaultdict
from pathlib import Path
from check_transmission import rows, index, verify, val

d=Path(sys.argv[1])
data=rows(d/'ai_gdp_sensitivity.csv')
original=index(d/'ai_shock_annual.csv','year')
bridge=index(d/'annual_ai_bridge.csv','year')
specs=defaultdict(dict)
families=defaultdict(set)
for r in data:
    families[r['family']].add(r['specification'])
    key=r['year'],r['scenario']
    assert key not in specs[r['specification']]
    specs[r['specification']][key]=r
assert set(families)=={'center','investment_trend','wealth','feedback'}
assert len(specs)==8
for spec,by in specs.items():
    assert set(by)==set(product(['2026','2027','2028','2029'],['B','I','W','IW']))
    b27,b28=by['2027','B'],by['2028','B']
    g0,a0=val(b27,'gdp_calendar_pct','ai_total_pp')
    g1,a1=val(b28,'gdp_calendar_pct','ai_total_pp')
    share=(a0-a1)/(g0-g1)*100
    starting=val(by['2026','B'],'gdp_level_bn')[0]
    for case in ('B','I','W','IW'):
        acc=0.
        prior=None
        for y in ('2026','2027','2028','2029'):
            r,b=by[y,case],by[y,'B']
            level,growth,ai_i,ai_w,ai,other=val(r,'gdp_level_bn','gdp_calendar_pct',
                                               'ai_direct_pp','ai_wealth_pp','ai_total_pp','non_ai_pp')
            b_level,b_growth=val(b,'gdp_level_bn','gdp_calendar_pct')
            verify(ai_i+ai_w,ai,(spec,y,case,'AI attribution sum'))
            verify(ai+other,growth,(spec,y,case,'GDP contribution sum'))
            verify(r['ai_share_of_slowdown_2028_pct'],share,(spec,y,case,'within-run slowdown share'))
            level_diff=level-b_level
            acc+=level_diff
            if prior is None:
                verify(level,starting,(spec,case,'same Q4 bridge'))
            else:
                verify(growth,100*(level/prior-1),(spec,y,case,'calendar growth implied by levels'))
            for k,want in [('gdp_growth_diff_pp',growth-b_growth),('gdp_level_diff_bn',level_diff),
                           ('gdp_level_diff_pct',100*level_diff/b_level),('cumulative_real_output_diff_bn',acc)]:
                verify(r[k],want,(spec,y,case,k))
            if spec=='center':
                for k in ('gdp_level_bn','gdp_calendar_pct','gdp_level_diff_bn','gdp_growth_diff_pp'):
                    verify(r[k],original[y,case][k],(spec,y,case,'original baseline output',k))
                if case=='B':
                    for k in ('ai_direct_pp','ai_wealth_pp','ai_total_pp','non_ai_pp','ai_real_bn'):
                        verify(r[k],bridge[y,'base'][k],(spec,y,case,'original annual contribution',k))
            prior=level
    print(spec,'AI decline share 2028',round(share,6),'%','2027 AI real',round(float(b27['ai_real_bn']),6),
          'W GDP loss',by['2027','W']['gdp_growth_diff_pp'],
          'IW GDP loss',by['2027','IW']['gdp_growth_diff_pp'])
print(len(specs),'full GDP parameter combinations checked:',len(data),'calendar rows.')
