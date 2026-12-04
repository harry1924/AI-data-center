"""Check frozen R2 anchor cases against the uploaded independent review."""
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

root=Path(sys.argv[1])
def table(name):
    with (root/'data'/name).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

def agree(label, actual, expected, rel=0, absolute=1e-8):
    assert math.isclose(float(actual),expected,rel_tol=rel,abs_tol=absolute),(label,actual,expected)
    print(label,actual,'PASS')

joint=table('joint_sensitivity.csv')
def spec(mpc,decay,lag,year):
    return next(r for r in joint if r['policy']=='fixed' and int(r['year'])==year
        and abs(float(r['mpc'])-mpc)<1e-6 and float(r['equity_decay'])==float(r['credit_decay'])==decay
        and r['wealth_lag']==lag and float(r['trend_growth'])==.018)

agree('2028 complete financing center level',spec(.014270095,.87,'center',2028)['gdp_level_pct'],-1.104792022106134)
agree('2028 persistent finance 3.2% MPC level',spec(.032,1,'center',2028)['gdp_level_pct'],-1.846588734730224)
agree('2027 persistent finance 3.2% MPC growth',spec(.032,1,'center',2027)['gdp_growth_pp'],-1.2283324051836075)
agree('Upper stress investment threshold / no service',spec(.04,1,'fast',2027)['threshold_zero'],598.0352346305921)
for case,policy,wanted in [
    ('full','fixed',-.9624344855978295),('without_service','fixed',-.9265759727638212),
    ('full','response',-.9034393123428908),('without_service','response',-.870203386148205)]:
    r=next(r for r in table('finance_decomposition.csv') if r['case']==case and r['policy']==policy and r['year']=='2027')
    agree(case+' '+policy+' growth 2027',r['gdp_growth_pp'],wanted)
counts=Counter(r['feasibility'] for r in table('thresholds.csv'))
assert counts=={'基准投资范围内':140,'超出基准投资':70}
print('Feasibility classes',dict(counts),'PASS')
v=json.loads((root/'data/run_metadata.json').read_text())['parameter_version']
for fname in ['ai_price_bridge.csv','joint_sensitivity.csv','finance_decomposition.csv',
              'equipment_sensitivity.csv','employment_sensitivity.csv','credit_macro.csv']:
    assert {r['parameter_version'] for r in table(fname)}=={v}
for k in ('研究报告.md','图集.html'):
    assert v in next(root.glob('*_'+k)).read_text()
print('Parameter provenance for report, gallery and supplements',v,'PASS')
robust=table('robustness.csv')
for name in ('equipment_va_25pct','equipment_va_50pct'):
    r=next(r for r in robust if r['case']==name and r['policy']=='fixed' and r['experiment']=='investment')
    assert abs(float(r['io_independent_residual']))<.01
    print(name, {x:round(float(r[x]),6) for x in ('first_round','io_direct_imports','first_round_wages','first_round_jobs','pce_gap','jobs_k','io_independent_residual')})
