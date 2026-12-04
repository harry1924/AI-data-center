"""Round 2 supplementary experiments. Standard v1.1 scenario definitions are preserved."""
from datetime import datetime, timezone
from hashlib import sha256
from itertools import product
from pathlib import Path

STAMP = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
VERSION = 'R2'

def version(data_dir):
    digest = sha256()
    for path in sorted([*data_dir.glob('parameters/*'), *data_dir.glob('credit/credit_scenario_paths.csv')]):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return 'R2-' + digest.hexdigest()[:12]

def investment_bridge(data_dir, p, read, write):
    price_fields = ('structure','equipment','software','power')
    # Only the external pipeline and the provisional attribution were observed in v1.
    external = {2026:(427.5,.80,58),2027:(780,.70,54)}
    rows = []
    for year in range(2026,2032):
        for asset, price_key, weight in zip(p['asset_names'],price_fields,p['asset_mix']):
            index = p[price_key+'_price_relative_2027'][year-2026]
            annual_real = p[f'baseline_ai_{year}']*weight
            annual_nominal = annual_real*index
            for q, quarterly_weight in enumerate(p['quarter_weights'],1):
                rows.append(dict(parameter_version=version(data_dir),year=year,asset=asset,quarter=q,
                    allocation_of_core_ai=weight,quarterly_weight=quarterly_weight,
                    scenario_ai_attribution=1,annual_nominal_ai_bn=annual_nominal,
                    price_index_2027_1=index,annual_real_ai_2027_bn=annual_nominal/index,
                    quarter_nominal_ai_bn=annual_nominal*quarterly_weight,
                    quarter_real_ai_2027_bn=annual_nominal/index*quarterly_weight,
                    external_pipeline_nominal_all_purposes=external.get(year,('','',''))[0],
                    external_ai_attribution_assumed=external.get(year,('','',''))[1],
                    legacy_unverified_nominal_addon=external.get(year,('','',''))[2],
                    source='独立研究情景。价格指数为分资产假定，外部管线与归因仅作对照。'))
    for year in range(2026,2032):
        assert abs(sum(r['quarter_real_ai_2027_bn'] for r in rows if r['year']==year)-p[f'baseline_ai_{year}'])<1e-9
    write(data_dir/'ai_price_bridge.csv',rows)

def extra_experiments(data_dir,p,macro,base,last,prior):
    from model import project, annualize, make_path, read, write
    scenario = next(row for row in read(data_dir/'parameters/scenarios.csv') if row['scenario']=='finance')
    numeric = {k:(v if i<3 or k in ('股票冲击类型','季度分布') else float(v)) for i,(k,v) in enumerate(scenario.items())}
    investment,efficiency,price,service = make_path(p,numeric)
    ver = version(data_dir)
    zero = [0]*20
    unit_investment = [-w for w in p['quarter_weights']]+[0]*16
    center_mpc = sum(m*w for m,w in zip(p['mpc_wealth'],p['household_equity']))/sum(p['household_equity'])

    def metric(base,last,prior,params,respond,I,eq,bp,svc=None,quality=False,equipment=False,price_path=None):
        return annualize(project(base,last,eq,bp,I,zero,price_path if price_path is not None else zero,params,respond,service=svc,
                                 quality_only=quality,equipment_only=equipment),prior)

    def growth_base(rate):
        if rate == p['annual_gdp_growth'][0]:
            return base,last,prior
        ratio=((1+rate)/(1+p['annual_gdp_growth'][0]))**.25
        alt_last=last*ratio
        return [v*ratio**(t+2) for t,v in enumerate(base)],alt_last,prior+alt_last-last

    sensitivities, paths = [], []
    for policy, mpc, equity_d, credit_d, lag, growth in product(
            ('fixed','response'), (center_mpc,.032,.04), (.87,1,1.02), (.87,1,1.02),
            ('center','fast'), dict.fromkeys((.01,p['annual_gdp_growth'][0],.027))):
        a_base,a_last,a_prior=growth_base(growth)
        params={**p,'mpc_wealth':[m*mpc/center_mpc for m in p['mpc_wealth']],
                'equity_quarter_decay':equity_d,'credit_quarter_decay':credit_d,
                'wealth_weights':p['wealth_weights'] if lag=='center' else [.25,.35,.25,.15]}
        respond = policy=='response'
        full=metric(a_base,a_last,a_prior,params,respond,investment,.2,150,service)
        unit=-metric(a_base,a_last,a_prior,params,respond,unit_investment,0,0)[0]['gdp_growth_pp']
        drag=-metric(a_base,a_last,a_prior,params,respond,zero,.2,150)[0]['gdp_growth_pp']
        target=(sum(a_base[:4])/a_prior-1)*100
        cap=p['baseline_ai_2027']
        root=(target-drag)/unit
        for year,row in enumerate(full[:3],2027):
            sensitivities.append(dict(parameter_version=ver,policy=policy,mpc=mpc,equity_decay=equity_d,
                credit_decay=credit_d,wealth_lag=lag,trend_growth=growth,year=year,
                baseline_2027_growth_pct=target,threshold_0_5pp=(.5-drag)/unit,
                threshold_1pp=(1-drag)/unit,threshold_zero=root,
                zero_feasibility='金融已达目标' if root<=0 else ('超出基准投资' if root>cap else '基准投资范围内'),**row))
    write(data_dir/'joint_sensitivity.csv',sensitivities)
    for kind,start in [('美股相对缺口',-.2),('利差相对基准_bp',150)]:
        for name,decay in [('逐步恢复',.87),('持续',1),('进一步恶化',1.02)]:
            for t in range(20):
                paths.append(dict(parameter_version=ver,variable=kind,path=name,decay=decay,
                                  quarter=f'{2027+t//4}Q{1+t%4}',shock=start*decay**t))
    write(data_dir/'financial_paths.csv',paths)

    split=[]
    for policy in ('fixed','response'):
        for case,svc in [('full',service),('without_service',None)]:
            rows=metric(base,last,prior,p,policy=='response',investment,.2,150,svc)
            for year,row in enumerate(rows,2027):
                split.append(dict(parameter_version=ver,policy=policy,case=case,year=year,**row))
    write(data_dir/'finance_decomposition.csv',split)

    eq_sens=[]
    equipment_cases={row['scenario']:row for row in read(data_dir/'parameters/scenarios.csv')}
    for policy in ('fixed','response'):
        for sc in ('efficiency','efficiency20'):
            s=equipment_cases[sc]
            s={k:(v if i<3 or k in ('股票冲击类型','季度分布') else float(v)) for i,(k,v) in enumerate(s.items())}
            inv,_,price_path,_=make_path(p,s)
            for quality in (False,True):
                rows=metric(base,last,prior,p,policy=='response',inv,0,0,quality=quality,equipment=True,price_path=price_path)
                for year,row in enumerate(rows[:3],2027):
                    eq_sens.append(dict(parameter_version=ver,policy=policy,case=sc,
                        physical_equipment_unchanged=quality,first_round_installation_jobs_held=quality,year=year,
                        target_nominal_investment_gap=-s['名义缺口或标准']*p['baseline_ai_2026']*s[f'{year}系数'],
                        feedback_jobs_k=row['jobs_k']-row['first_round_jobs'],**row))
    write(data_dir/'equipment_sensitivity.csv',eq_sens)
    employment=[]
    for policy, scale, secondary in product(('fixed','response'),(.75,1,1.25),(3.6,4.8,6)):
        params={**p,'sector_jobs':[j*scale for j in p['sector_jobs']],'employment_per_va':secondary}
        row=metric(base,last,prior,params,policy=='response',[x*100 for x in unit_investment],0,0)[0]
        employment.append(dict(parameter_version=ver,policy=policy,first_round_jobs_scale=scale,
                               subsequent_jobs_k_per_bn_annual=secondary,jobs_k=row['jobs_k'],gdp_gap=row['gdp_gap']))
    write(data_dir/'employment_sensitivity.csv',employment)

    path=data_dir/'credit/credit_scenario_paths.csv'
    if path.exists():
        flows=read(path)
        macro_rows=[]
        for scenario in sorted({r['scenario'] for r in flows}):
            f=[r for r in flows if r['scenario']==scenario]
            assert len(f)==20
            f=sorted(f,key=lambda r:r['quarter'])
            i=[float(r['investment_gap_real_bn']) for r in f]
            svc=[(float(r['service_pce_gap_real_bn']),float(r['service_exports_gap_real_bn'])) for r in f]
            spreads=[float(r['residual_credit_spread_bp']) for r in f]
            for policy in ('fixed','response'):
                q=project(base,last,0,spreads,i,zero,zero,p,policy=='response',service=svc)
                for year,row in enumerate(annualize(q,prior),2027):
                    macro_rows.append(dict(parameter_version=ver,scenario=scenario,policy=policy,year=year,**row))
        write(data_dir/'credit_macro.csv',macro_rows)
