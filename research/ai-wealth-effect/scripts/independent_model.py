import csv,json,sys,math
from pathlib import Path
import numpy as np
loc=Path(sys.argv[1])/'data'
def read(name):
    return list(csv.DictReader((loc/name).open(encoding='utf-8-sig')))
par=json.loads((loc/'parameters.json').read_text())
ins=read('model_inputs.csv'); ix={q['quarter']:i for i,q in enumerate(ins)}
out=read('quarterly.csv'); annual=read('annual.csv'); source=read('equity_inputs.csv')
y=np.array([float(t['gdp_saar_bn']) for t in ins])
pr=np.array([float(t['pce_price']) for t in ins])
g=np.array([float(t['gain_ai_bn']) for t in ins])
g_all=np.array([float(t['gain_resident_listed_bn']) for t in ins])
N=len(y)
i,j=np.indices((N,N)); valid=i>=j
p=par['center']
def compute(g,p):
    # Convolution via full impulse matrix and direct finite sums, separate from model.py recursion.
    kernel=np.where(valid,p['permanence']+(1-p['permanence'])*p['decay']**(i-j),0)
    W=kernel@g/pr
    L=np.array([sum(p['weights'][d]*W[t-d] for d in range(min(len(p['weights']),t+1))) for t in range(N)])
    return W,L*p['mpc']
def almost(x,y):
    return math.isclose(float(x),float(y),abs_tol=1e-9,rel_tol=1e-10)
for gain, ai in [(g,True),(g_all,False)]:
    lab='ai' if ai else 'all'
    W,C=compute(gain,p); D=C*p['domestic']
    for row in out:
        t=ix[row['quarter']]
        real_spending=C[t]; va=D[t]
        if ai:
            assert almost(row['stock_ai_real_bn'],W[t])
            assert almost(row['pce_ai_actual_q_bn'],C[t]/4)
            assert almost(row['domestic_ai_actual_q_bn'],D[t]/4)
        assert almost(row[f'pce_{lab}_saar_bn'],real_spending)
        assert almost(row[f'domestic_{lab}_saar_bn'],va)
        assert almost(row[f'gdp_level_{lab}_pct'],100*D[t]/y[t])
        assert almost(row[f'gdp_qoq_{lab}_exact_pp'], 100*((y[t]/y[t-1])**4 - ((y[t]-D[t])/(y[t-1]-D[t-1]))**4))
        assert almost(row[f'gdp_yoy_{lab}_exact_pp'],100*(y[t]/y[t-4]-(y[t]-D[t])/(y[t-4]-D[t-4])))
        if f'rolling4_{lab}_pp' in row:
            y0=y[t-7:t-3].mean(); y1=y[t-3:t+1].mean()
            d0=D[t-7:t-3].mean(); d1=D[t-3:t+1].mean()
            assert almost(row[f'rolling4_{lab}_pp'],100*(d1-d0)/y0)
            assert almost(row[f'rolling4_{lab}_exact_pp'],100*(y1/y0-(y1-d1)/(y0-d0)))
        if ai and row['ai_direct_pp']:
            assert almost(row['gdp_growth_saar_pct'],sum(float(row[k]) for k in ('ai_direct_pp','non_ai_residual_pp','gdp_qoq_ai_pp')))
    for ann in annual:
        t=ix[ann['year']+'Q4']; d0=D[t-7:t-3].mean(); d1=D[t-3:t+1].mean()
        y0=y[t-7:t-3].mean(); y1=y[t-3:t+1].mean()
        assert almost(ann[f'growth_{lab}_pp'],100*(d1-d0)/y0)
        assert almost(ann[f'growth_{lab}_exact_pp'],100*(y1/y0-(y1-d1)/(y0-d0)))
        assert almost(ann[f'pce_{lab}_saar_bn'],C[t-3:t+1].mean())
bridge=read('bridge.csv')
for k in ['q3_pp','annual_pp','q3_level_pct']:
    assert almost(float(bridge[0][k])+sum(float(r['delta_'+k]) for r in bridge[1:]),bridge[-1][k])
for r in source:
    if r['status']!='published' or not r['balance_change_bn']:continue
    assert almost(r['balance_change_bn'],sum(float(r[k]) for k in ['gain_official_bn','transaction_nsa_bn','implied_other_bn']))
for r in read('ai_attribution_firm_quarter.csv'):
    assert r['shares_filed']<r['date'] and r['shares_period']<r['date']
    assert almost(r['opening_cap_bn'],float(r['opening_price'])*float(r['split_multiplier'])*float(r['shares_reported'])/1e9)
print('Independent matrix path matches all',len(out),'quarterly and',len(annual),'annual rows; quarterly decomposition, quarterly value units, annual ratio, bridge add-up, share filing date and balance identities pass')
print('Year 2026:',annual[-1])
