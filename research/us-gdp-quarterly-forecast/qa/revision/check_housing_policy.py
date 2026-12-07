"""Audit housing stock arithmetic, common bridge, and identical shock exogenous inputs."""
from math import fsum
from pathlib import Path
import json
import sys
from check_annual import read
from check_shocks import near, ix

data=Path(sys.argv[1])
cfg=json.loads((data/'housing_wealth_parameters.json').read_text())
policy=ix(read(data/'assumptions.csv'),'quarter','scenario')
quarters=sorted({q for q,_ in policy})
for q in quarters:
    for case in ('I','W','IW'):
        assert {k:v for k,v in policy[q,case].items() if k!='scenario'}=={
            k:v for k,v in policy[q,'base'].items() if k!='scenario'},(q,case)
print('All 13 policy rows match unchanged for each isolated shock.')
hist=read(data/'housing_wealth_history.csv')
gain=[]
prior=None
for row in hist:
    q=row['quarter']
    if prior is None:
        gain.append(0)
    else:
        ratio=float(row['housing_price_index'])/float(prior['housing_price_index'])
        nominal=float(prior['housing_owner_real_estate_nominal_bn'])
        p0=float(prior['housing_pce_price_index_2017_100'])/100
        p1=float(row['housing_pce_price_index_2017_100'])/100
        reprice=nominal*(ratio-1)
        nominal_real_difference=(nominal+reprice)/p1-nominal/p0
        near(reprice,row['housing_model_nominal_price_gain_bn'],(q,'nominal revaluation'))
        near(nominal_real_difference,row['housing_model_real_price_gain_bn'],(q,'real revaluation'))
        gain.append(gain[-1]+nominal_real_difference)
    near(gain[-1],row['housing_cumulative_real_gain_bn'],(q,'stock'))
    lag=fsum(w*v for w,v in zip(cfg['calibrated_lag_q0_to_q7'],reversed(gain)))
    consume=cfg['central_annual_mpc']*lag
    near(consume,row['housing_consumption_saar_bn'],(q,'gross PCE SAAR'))
    near(consume*(1-cfg['gross_import_share']),row['housing_domestic_pce_saar_bn'],
         (q,'housing import'))
    prior=row
print('Housing stock and real revaluations, lagged consumption and imports:',len(hist),'quarterly rows.')
ref=ix(read(data/'quarterly.csv'),'quarter','scenario')
cases=read(data/'housing_sensitivity_quarterly.csv')
for row in cases:
    q=row['quarter']
    base=ref[q,'base']
    if q=='2026Q4':
        near(row['gdp_qoq_saar_pct'],base['gdp_qoq_saar_pct'],(q,'same nowcast'))
    near(row['gdp_growth_diff_pp'],float(row['gdp_qoq_saar_pct'])-float(base['gdp_qoq_saar_pct']),
         (q,row['scenario'],'full model GDP variation'))
assert len({float(r['gdp_qoq_saar_pct']) for r in cases if r['quarter']=='2027Q1'})==4
print('All',len(cases),'GDP sensitivities recomputed; Q4 common and next quarter distinct.')
