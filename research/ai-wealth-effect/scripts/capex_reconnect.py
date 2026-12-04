"""Re-run the reviewed CAPEX kernel, varying only equity/wealth inputs."""
from pathlib import Path
from copy import deepcopy
from contextlib import contextmanager
import importlib.util
import sys

from model import DATA, ROOT, P, out, rows, close, project

CAPEX = ROOT.parent / 'ai-capex-us-impact'
CASES = ('std_recover', 'returns', 'finance', 'finance_global')

@contextmanager
def original_model():
    sys.path.insert(0, str(CAPEX))
    try:
        spec = importlib.util.spec_from_file_location('capex_reference', CAPEX/'model.py')
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.path.remove(str(CAPEX))

def reconnect():
    import json
    p = json.loads((CAPEX/'data/parameters/core.json').read_text())
    scenarios = rows(CAPEX/'data/parameters/scenarios.csv')
    observations = {r['observation_date']:r for r in rows(CAPEX/'data/raw/macro_quarterly.csv')}
    anchor = observations[p['gdp_quarter_anchor']]
    deflator = float(anchor['GDP'])/float(anchor['GDPC1'])*(1+p['annual_gdp_inflation_2027'])
    last = float(anchor['GDPC1'])*deflator*(1+p['annual_gdp_growth'][0])**.25/4
    prior = last+sum(float(observations[d]['GDPC1'])*deflator/4 for d in
                    ('2026-01-01','2026-04-01','2026-07-01'))
    base = []
    for t in range(20):
        base.append((base[-1] if base else last)*(1+p['annual_gdp_growth'][t//4])**.25)
    reference = {(r['scenario'],r['policy'],int(r['year'])):r
                 for r in rows(CAPEX/'data/annual.csv')}
    output = []
    with original_model() as m:
        selected = [s for s in scenarios if s['scenario'] in CASES]
        assert {'std_recover','returns','finance'}.issubset(s['scenario'] for s in selected)
        for raw in selected:
            s = {k:(v if i<3 or k in ('股票冲击类型','季度分布') else float(v))
                 for i,(k,v) in enumerate(raw.items())}
            inv, efficiency, price, service = m.make_path(p,s)
            equity = s['股票跌幅']*(p['ai_equity_exposure_share'] if s['股票冲击类型']=='ai' else 1)
            for policy in ('fixed','response'):
                def run(params, independent_credit=False):
                    credit = s['信用基点']
                    # Preserve confidence path when varying equity persistence.
                    if not independent_credit:
                        return m.project(base,last,equity,credit,inv,efficiency,price,params,
                                         policy=='response',service=service,foreign_equity=s['海外股票跌幅'])
                    trial = m.project(base,last,equity,credit,inv,efficiency,price,params,
                                      policy=='response',service=service,foreign_equity=s['海外股票跌幅'])
                    # Rebuild dynamic closure with the original non-wealth paths.
                    out_q = []
                    for t, (old,new) in enumerate(zip(legacy_q,trial)):
                        row = dict(old)
                        row['wealth'] = new['wealth']
                        row['wealth_pce'] = new['wealth']/P['center']['domestic']
                        lag_income = sum(w*out_q[t-i]['labor_income'] for i,w in enumerate(p['income_weights']) if 0<i<=t)
                        adjustment = old['first_round_labor']-p['labor_income_share']*old['first_round']
                        a = p['mpc_income']*(1-p['effective_tax'])
                        slope = a*p['labor_income_share']*p['income_weights'][0]
                        constant = a*(adjustment*p['income_weights'][0]+lag_income)
                        pol = (p['policy_decay']*(out_q[-1]['policy_effect'] if t else 0)
                               -p['policy_feedback']*(out_q[t-2]['gdp_gap'] if t>=2 else 0)) if policy=='response' else 0
                        domestic = p['consumption_domestic']
                        gap = (old['first_round']+row['wealth']+old['credit']+old['other']+pol+domestic*constant)/(1-domestic*slope)
                        row.update(gdp_gap=gap,policy_effect=pol,labor_income=p['labor_income_share']*gap+adjustment,
                                   income=domestic*(slope*gap+constant),
                                   pce_gap=slope*gap+constant+row['wealth_pce']+old['service_pce'])
                        close(gap,row['first_round']+row['wealth']+row['credit']+row['other']+row['policy_effect']+row['income'])
                        out_q.append(row)
                    return out_q

                legacy_q = run(p)
                legacy = m.annualize(legacy_q,prior)
                for i, old in enumerate(legacy):
                    ref = reference[s['scenario'],policy,2027+i]
                    for k in ('gdp_gap','gdp_growth_pp','wealth','first_round','credit'):
                        close(old[k],float(ref[k]))
                for name,decay in [('中心快速回撤修复',.55),('中心原持续性',p['equity_quarter_decay']),('中心缺口维持',1.)]:
                    params = deepcopy(p)
                    spec = P['center']
                    params['equity_quarter_decay'] = decay
                    params['wealth_weights'] = spec['weights']
                    params['mpc_wealth'] = [spec['mpc']*spec['domestic']/p['consumption_domestic']]*len(p['mpc_wealth'])
                    new = m.annualize(run(params,True),prior)
                    for i,(old,a) in enumerate(zip(legacy,new)):
                        for key in ('first_round','credit','confidence','investment'): close(old[key],a[key])
                        output.append(dict(scenario=s['scenario'],policy=policy,case=name,year=2027+i,
                           equity_decay=decay,stock_gap_initial_pct=equity,
                           original_mpc_us=sum(w*v for w,v in zip(p['household_equity'],p['mpc_wealth']))/sum(p['household_equity']),
                           published_growth_pp=old['gdp_growth_pp'],updated_growth_pp=a['gdp_growth_pp'],
                           delta_growth_pp=a['gdp_growth_pp']-old['gdp_growth_pp'],
                           published_level_pct=old['gdp_level_pct'],updated_level_pct=a['gdp_level_pct'],
                           wealth_published_bn=old['wealth'],wealth_updated_bn=a['wealth'],
                           income_delta_bn=a['income']-old['income'],policy_delta_bn=a['policy_effect']-old['policy_effect'],
                           first_round_bn=a['first_round'],credit_bn=a['credit'],confidence_bn=a['confidence']))
    out('capex_reconnect.csv', output)
    print(f'CAPEX held original investment, first-round VA, credit and confidence fixed, matched {len(output)//3} legacy annual rows and evaluated {len(output)} replacements.')

def timing():
    ds = [str(i) for i in range(16)]
    specs = {'旧4季度':{**P['center'],'weights':[.1,.2,.3,.4]},'中心6季度':P['center'],'AER校准8季度':P['high']}
    paths = {'持续升值':{0:1000},'四季度后全额回撤':{0:1000,4:-1000},
             '首季下跌':{0:-1000}}
    out_rows = []
    for label,s in specs.items():
        for shock, amounts in paths.items():
            g = {d:amounts.get(int(d),0) for d in ds}
            for d,r in project(ds,g,dict.fromkeys(ds,1),s).items():
                out_rows.append(dict(spec=label,shock=shock,lag_quarters=d,shock_bn=g[d],
                     annual_mpc=s['mpc'],pce_saar_bn=r['pce_saar_bn'],domestic_saar_bn=r['domestic_saar_bn']))
    out('timing_profiles.csv',out_rows)
    print(f'Timing generated {len(out_rows)} rows: plus, minus, and signed reversal paths.')

if __name__ == '__main__':
    reconnect()
    timing()
