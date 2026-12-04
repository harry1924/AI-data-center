"""Independent aggregate check. Uses simultaneous matrix solve, never imports deliverable model."""
import csv,json,math,sys
from pathlib import Path
import numpy as np
root=Path(sys.argv[1])
def read(p):
    return list(csv.DictReader((root/'data'/p).open(encoding='utf-8-sig')))
p=json.loads((root/'data/parameters/core.json').read_text())
quarters, annual, thresholds = map(read, ('quarterly.csv','annual.csv','thresholds.csv'))
scenarios = {r['scenario']:r for r in read('parameters/scenarios.csv')}
weights = np.asarray(p['quarter_weights'])
mix = np.asarray(p['asset_mix'])
dva = np.asarray(p['domestic_va'])
labor = p['labor_income_share']
net_income_to_pce=p['mpc_income']*(1-p['effective_tax'])
cshare=p['consumption_domestic']
nt=20
def shift(n):
    return np.diag(np.ones(nt-n),-n)
I=np.eye(nt)
cl = sum(w * shift(i) for i,w in enumerate(p['income_weights']))
wl = sum(w * shift(i) for i,w in enumerate(p['wealth_weights']))
ll = sum(w * shift(i) for i,w in enumerate(p['credit_weights']))
lag1=shift(1)
lag2=shift(2)
lag4=shift(4)
half=p['equity_quarter_decay']**np.arange(nt)
credit_half=p['credit_quarter_decay']**np.arange(nt)
wealth_q_per_stock_point = (.25*1000)*np.dot(p['mpc_wealth'],p['household_equity'])
policy_r= np.linalg.solve(I-p['policy_decay']*lag1, -p['policy_feedback']*lag2)
capital_r=[np.linalg.inv(I-(1-decay)*lag1) for decay in p['asset_depreciation_q']]
def compute(policy,q,eq,spread,eff,service_pce=None,service_x=None,equipment_only=False,foreign_equity=0):
    qmix=np.array([0,1,0,0]) if equipment_only else mix
    inventory=p['inventory_equipment']*qmix[1]*(lag1-I)@q
    dv=np.dot(dva,qmix)*q + dva[1]*inventory
    dy_first=np.dot(p['sector_labor'],qmix)*q + p['sector_labor'][1]*inventory
    j_first=4*(np.dot(p['sector_jobs'],qmix)*q + p['sector_jobs'][1]*inventory)
    foreign = 250*np.dot(p['mpc_wealth'],p['household_foreign_equity'])*foreign_equity
    wealthc=-(wealth_q_per_stock_point*eq+foreign)*(wl@half)
    financial=-(p['credit_effect_per_100bp']/400)*spread*ll@credit_half
    confidence=-eq*p['confidence_per_stock_100pct']*half
    local=p['local_per_construction_gap']*qmix[0]*lag2@q
    realloc=-p['flex_reallocation']*lag4@dv
    capital = sum(weight*cap_r@q for weight,cap_r in zip(qmix,capital_r))
    prod=p['capital_service_per_q']*lag4@capital+eff
    service_c = service_pce if service_pce is not None else np.zeros(nt)
    service_exports = service_x if service_x is not None else np.zeros(nt)
    service_va = p['service_pce_domestic']*service_c+p['service_export_domestic']*service_exports
    r=policy_r if policy=='response' else np.zeros((nt,nt))
    shock = dv + cshare*wealthc + financial + confidence + local + realloc + prod*p['include_productivity'] + service_va
    nonfirst = np.linalg.solve(I-cshare*net_income_to_pce*labor*cl-r,shock-dv + cshare*net_income_to_pce*cl@dy_first + r@dv)
    y = nonfirst+dv
    c = wealthc + net_income_to_pce * cl@(dy_first+labor*nonfirst) + service_c
    j = j_first + 4*p['employment_per_va']*nonfirst
    io_columns = [('io_direct_imports','io_direct_import'),('io_intermediate_imports','io_intermediate_import'),
                  ('io_nonproduced_gap','io_nonproduced')]
    io_detail = {output:np.dot(p[key],qmix)*q + p[key][1]*inventory
                 for output,key in io_columns if key in p}
    if len(io_detail)==3:
        io_detail['io_independent_residual']=q+inventory-sum(io_detail.values())-dv
    return {**io_detail,'investment':q, 'first_round':dv,'inventory':inventory,'wealth':wealthc*cshare,'credit':financial,
            'confidence':confidence,'local':local,'reallocation':realloc,'productivity':prod,'gdp_gap':y,
            'pce_gap':c,'jobs_k':j,'service_va':service_va,'capital_stock':capital}
def path(o):
    y=np.asarray([float(o[f'{i}系数']) for i in range(2027,2032)])
    size=float(o['名义缺口或标准'])
    w={'base':weights,'front':np.array(p['quarter_weights_front']),'back':np.array(p['quarter_weights_back'])}[o['季度分布']]
    k=o['投资源']
    if k=='delay':
        scheduled=np.pad(w*size,(0,16))
        q=(shift(int(float(o['延期季度'])))-I)@scheduled
    elif k=='efficiency':
        eq_base=mix[1]*np.array([p[f'baseline_ai_{i}'] for i in range(2027,2032)])
        discount=float(o['设备价格跌幅'])*y
        nominal=-size*p['baseline_ai_2026']*y
        q=np.kron((eq_base+nominal)/(1-discount)-eq_base,w)
    else:
        if k=='target_growth':
            size=p['baseline_ai_2027']-p['baseline_ai_2026']*(1+size)
        if k in ('rate','same_growth'):
            size *= p['baseline_ai_2026']
        if k=='same_growth':
            y=np.array([p[f'baseline_ai_{i}'] for i in range(2027,2032)])/p['baseline_ai_2027']
        q=-size*np.kron(y,w)
    eff=np.kron(y*float(o['效率增量']),w)
    service_pce=np.kron(-y*float(o['首年存量服务消费损失']),w)
    service_x=np.kron(-y*float(o['首年存量服务出口损失']),w)
    return q,eff,service_pce,service_x
def arr(rs,col):
    return np.array([float(r[col]) for r in rs])
def largest():
    failures=[]
    abs_err=0
    for scenario,o in scenarios.items():
        q,eff,servc,servx=path(o)
        equity=float(o['股票跌幅'])*(p['ai_equity_exposure_share'] if o['股票冲击类型']=='ai' else 1)
        for policy in ['fixed','response']:
            qs=[r for r in quarters if (r['scenario'],r['policy'])==(scenario,policy)]
            ys=[r for r in annual if (r['scenario'],r['policy'])==(scenario,policy)]
            c=compute(policy,q,equity,float(o['信用基点']),eff,servc,servx,o['投资源']=='efficiency',float(o['海外股票跌幅']))
            for col, vs in c.items():
                err=float(np.max(abs(vs-arr(qs,col))))
                abs_err=max(abs_err,err)
                if err>1e-8:
                    failures.append((scenario,policy,col,err))
                if col in ys[0]:
                    by_q = vs.reshape(-1,4)
                    agg = by_q.mean(axis=1) if col=='jobs_k' else (by_q[:,-1] if col=='capital_stock' else by_q.sum(axis=1))
                    if np.max(abs(agg-arr(ys,col)))>1e-8:
                        failures.append((scenario,policy,col,'annual'))
            additive=['first_round','wealth','credit','income','other','policy_effect']
            assert np.max(abs(sum(arr(qs,col) for col in additive)-c['gdp_gap']))<1e-8, (scenario,policy,failures)
            assert np.max(abs(c['gdp_gap']*100/arr(qs,'baseline_gdp')-arr(qs,'gdp_level_pct')))<1e-8
            assert np.max(abs(c['investment']+c['inventory']-arr(qs,'imports')-c['first_round']))<1e-8
            ya = c['gdp_gap'].reshape(-1,4).sum(axis=1)
            ba = arr(ys,'baseline_gdp')
            growth_gap=100*((ba[1:]+ya[1:])/(ba[:-1]+ya[:-1])-ba[1:]/ba[:-1])
            assert np.max(abs(growth_gap-arr(ys,'gdp_growth_pp')[1:]))<1e-8
            gq, bq =c['gdp_gap'],arr(qs,'baseline_gdp')
            event_q =100*(((gq[1:]+bq[1:])/(gq[:-1]+bq[:-1]))**4 - (bq[1:]/bq[:-1])**4)
            assert np.max(abs(event_q-arr(qs,'gdp_saar_pp')[1:]))<1e-8
            if scenario.startswith('delay'):
                assert abs(sum(q))<1e-12
                assert np.max(abs(arr(qs,'deferred_balance')+np.cumsum(q)))<1e-8
                assert math.isclose(arr(qs,'deferred_balance')[-1],0,abs_tol=1e-8)
            if scenario.startswith('std') or scenario.startswith('rate'):
                assert max(abs(arr(qs,'service_va')))==0.0
            if scenario in ('std_recover','rate_recover'):
                print(scenario,policy,'2027:',[(col,round(float(c[col][:4].sum())/(4 if col=='jobs_k' else 1),6)) for col in ['first_round','gdp_gap','pce_gap','jobs_k']])
            if scenario=='std_recover' and policy=='fixed':
                prev_annual=100*ya[0]/float(ys[0]['gdp_growth_pp'])
    assert not failures, failures
    z,timing=np.zeros(nt),np.pad(-weights,(0,16))
    for r in thresholds:
        annual_j=compute(r['policy'],timing*float(r['investment_gap']),float(r['stock_drop']),float(r['spread_bp']),z)['gdp_gap'][:4].sum()
        assert abs(-100*annual_j/prev_annual-float(r['target_pp']))<1e-9
    print(len(quarters),'quarterly rows',len(annual),'annual rows',len(thresholds),'threshold combinations independently matched; max main-row err:',abs_err)
    for policy in ['fixed','response']:
        a=cshare*net_income_to_pce*labor*np.asarray(p['income_weights'])
        coeff=-a
        coeff[0]+=1
        if policy=='response':
            coeff=np.convolve(coeff,np.array([1,-p['policy_decay']]))
            coeff[2]+=p['policy_feedback']
        roots=np.roots(coeff)
        print('Characteristic roots:',policy,roots, 'largest magnitude',max(abs(roots)))
        assert max(abs(roots))<1
largest()
