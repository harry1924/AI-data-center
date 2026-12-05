"""Independent diagnostics for domestic historical equipment to project bridge."""
from math import exp, log, fsum
from pathlib import Path
from statistics import mean, median
import json
import sys

from check_annual import read
from check_shocks import near

root=Path(sys.argv[1])
hist=read(root/'ai_investment_historical_bridge.csv')
params=json.loads((root/'ai_wealth_assumptions.json').read_text())
start,end=params['equipment_history_trends']['center']
series=read(root/'raw/ai_wealth/B935RX1Q020SBEA.csv')
def quarter(date):
    return f'{date[:4]}Q{1+(int(date[5:7])-1)//3}'
train=[(i,log(float(r['B935RX1Q020SBEA']))) for i,r in enumerate(series)
       if start<=quarter(r['observation_date'])<=end]
xm,ym=mean(x for x,_ in train), mean(y for _,y in train)
slope=fsum((x-xm)*(y-ym) for x,y in train)/fsum((x-xm)**2 for x,_ in train)
seq={quarter(r['observation_date']):i for i,r in enumerate(series)}
overlap=[]
for row in hist:
    q=row['quarter']
    if not row['nipa_real_computers_bn']:
        continue
    actual=float(row['nipa_real_computers_bn'])
    trend=exp(ym+slope*(seq[q]-xm))
    common=min(actual,trend)
    fitted=float(row['in_trend_ai_share'])*common
    excess=(actual-common)*float(row['above_trend_ai_share'])
    est=fitted+excess
    near(trend,row['counterfactual_trend_bn'],(q,'historical trend'))
    near(est,row['ai_real_hardware_bn'],(q,'historical equipment attribution'))
    near(est*float(row['nipa_nominal_computers_bn'])/actual,row['ai_nominal_hardware_bn'],(q,'nominal identity'))
    if row['used_for_scaler']=='True':
        overlap.append(float(row['ai_nominal_hardware_bn'])/float(row['fed_comparable_ai_equipment_proxy_bn']))
    assert row['capex_status']=='historic_nipa_census_estimate'
for row in hist:
    if not row['median_pipeline_calibration']:
        continue
    near(median(overlap),row['median_pipeline_calibration'],(row['quarter'],'median bridge'))
old={x['quarter']:x for x in hist}
for q in ('2024Q4','2025Q1','2026Q2','2026Q3'):
    x=old[q]
    print(q,'previous → revised real proxy SAAR',x['prior_ai_gross_bn'],x['ai_gross_bn'])
print('Overlapping project/estimated equipment rows:',len(overlap),'median:',median(overlap))
