"""Independently verify horizon, information-set claims and published error-table arithmetic."""
from pathlib import Path
from statistics import mean
import math
import csv
import sys
root=Path(sys.argv[1])/'data'/'external'
def dr(name):
    with (root/name).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))
def ord(x):
    return int(x[:4])*4+int(x[-1])
rows=dr('realtime_gdp_backtest.csv')
summary=dr('realtime_gdp_accuracy.csv')
for r in rows:
    assert ord(r['origin'])==ord(r['training_last_period'])+1
    assert ord(r['target'])-ord(r['training_last_period'])==int(r['horizon_quarters'])
    assert math.isclose(float(r['forecast_saar_pct'])-float(r['actual_saar_pct']),float(r['error_pp']),abs_tol=1e-12)
for r in summary:
    x=[float(a['error_pp']) for a in rows if all(a[k]==r[k] for k in ('information_set','model','horizon_quarters'))
       and (r['sample']=='all' or (a['covid_target']=='True')==r['sample'].startswith('pandemic'))]
    assert len(x)==int(r['n'])
    for p,v in [('bias_pp',mean(x)),('mae_pp',mean(map(abs,x))),('rmse_pp',math.sqrt(mean(a*a for a in x)))]:
        assert math.isclose(float(r[p]),v,abs_tol=1e-12,rel_tol=1e-11)
print('Real-time benchmark release/horizon consistency:',len(rows),'errors;',len(summary),'summary rows reproduced.')
print('SPF horizons:', sorted(set(int(r['horizon_quarters']) for r in rows if r['model']=='SPF_median')))
model_root=root.parent
def forecast_rows(name):
    return list(csv.DictReader((model_root/name).open(encoding='utf-8-sig')))
if (model_root/'model_backtest.csv').is_file():
    obs=forecast_rows('model_backtest.csv')
    sums=forecast_rows('model_backtest_summary.csv')
    for row in obs:
        assert ord(row['target'])-ord(row['origin'])==int(row['horizon'])
        assert math.isclose(float(row['actual_saar_pct'])-float(row['predicted_saar_pct']),float(row['error_pp']),abs_tol=1e-11)
    for row in sums:
        vals=[float(a['error_pp']) for a in obs if a['model']==row['model'] and a['horizon']==row['horizon']
              and (row['period']=='all' or ('2020Q1'<=a['target']<='2021Q4')==(row['period']=='pandemic'))]
        assert len(vals)==int(row['n'])
        for k,value in [('bias_pp',mean(vals)),('mae_pp',mean(map(abs,vals))),('rmse_pp',math.sqrt(mean(q*q for q in vals)))]:
            assert math.isclose(float(row[k]),value,abs_tol=1e-12,rel_tol=1e-11)
    print('Latest-vintage pseudo forecast:',len(obs),'comparisons;',len(sums),'summary rows match.')
