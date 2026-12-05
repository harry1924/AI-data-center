"""Earnings-cycle stress matrix and one-family-at-a-time GDP sensitivities."""
from statistics import mean
from forecast import aipaths, annualize, build, date_step, gdp_data, policies, read, wealth_history, write
from integration import SHOCK_LEVELS, STOCK_LEVELS, bridges, real_ai, shock_inputs
from build_ai_wealth_paths import WCAL, equity_paths, market_update, spending

GROWTH_CASES=('base','minus10pp','50','25','0','-20')
STOCK_CASES=(0,10,20,30)
QUARTERS=[date_step('2026Q4',t) for t in range(13)]

def common_policies(names):
    base=[r for r in policies() if r['scenario']=='base']
    return [dict(r,scenario=s) for r in base for s in names]

def grid_inputs(source):
    previous=mean(real_ai(source[f'2026Q{i}','base']) for i in range(1,5))
    planned=mean(real_ai(source[f'2027Q{i}','base']) for i in range(1,5))
    trend=100*(planned/previous-1)
    ramped=sum(real_ai(source[f'2027Q{i}','base'])*i/4 for i in range(1,5))/4
    scenarios={}
    paths=source.copy()
    inputs=[]
    market={r['quarter']:r for r in read('ai_wealth_market_scenarios.csv') if r['scenario']=='base'}
    for case in GROWTH_CASES:
        goal=trend if case=='base' else trend-10 if case=='minus10pp' else float(case)
        target=previous*(1+goal/100)
        max_wedge=(planned-target)/ramped
        assert -1e-12<=max_wedge<=1,f'{case}: negative deliveries'
        for fall in STOCK_CASES:
            key=f'{case}|{fall}'
            meta=dict(investment_case=case,stock_drop_pct=fall,ai_investment_growth_2027_pct=goal,
                      ai_real_2027_bn=target,max_investment_wedge_pct=100*max_wedge)
            scenarios[key]=meta
            for t,q in enumerate(QUARTERS):
                base=source[q,'base']
                wealth=source[q,'W']
                wedge=max_wedge*min(t/4,1)
                new=dict(base)
                new.update({k:base[k]*(1-wedge) for k in SHOCK_LEVELS})
                new.update({k:base[k]+(wealth[k]-base[k])*fall/20 for k in STOCK_LEVELS})
                paths[q,key]=new
                assert min(new[k] for k in SHOCK_LEVELS)>=0
                base_mark=float(market[q]['end_ai_basket_bn']) if q in market else None
                ratio=1-fall/100 if q in market else 1.
                inputs.append(dict(quarter=q,**meta,investment_wedge_pct=100*wedge,ai_real_bn=real_ai(new),
                    ai_stock_price_vs_base=ratio,ai_stock_nominal_gap_bn=base_mark*(ratio-1) if base_mark else 0.,
                    **{k:new[k] for k in (*SHOCK_LEVELS,*STOCK_LEVELS)}))
            assert abs(mean(real_ai(paths[f'2027Q{i}',key]) for i in range(1,5))-target)<1e-8
    write('ai_stress_inputs.csv',inputs)
    return paths,scenarios

def stress(history,source,wealth):
    paths,scenarios=grid_inputs(source)
    names=tuple(scenarios)
    quarters,_,_,_,levels=build(history,paths,wealth,scenarios=names,policy_rows=common_policies(names),
                                forecast_only=True)
    annual=list(annualize(levels))
    for rows,period,metric,divisor in [(quarters,'quarter','gdp_qoq_saar_pct',4),
                                       (annual,'year','gdp_calendar_pct',1)]:
        baseline={r[period]:r for r in rows if r['scenario']=='base|0'}
        cumulative=dict.fromkeys(names,0.)
        output=[]
        for row in sorted(rows,key=lambda r:r[period]):
            key=row['scenario']
            base=baseline[row[period]]
            level=row['gdp_level_bn']-base['gdp_level_bn']
            cumulative[key]+=level/divisor
            output.append({period:row[period],'status':row['status'],**scenarios[key],metric:row[metric],
                'gdp_growth_diff_pp':row[metric]-base[metric],'gdp_level_bn':row['gdp_level_bn'],
                'gdp_level_diff_bn':level,'gdp_level_diff_pct':100*level/base['gdp_level_bn'],
                'cumulative_real_output_diff_bn':cumulative[key]})
        file='ai_stress_quarterly.csv' if period=='quarter' else 'ai_stress_annual.csv'
        write(file,output)
    for r in read('ai_shock_annual.csv'):
        case,fall={'B':('base',0),'I':('minus10pp',0),'W':('base',20),'IW':('minus10pp',20)}[r['scenario']]
        key=f'{case}|{fall}'
        ref=next(v for v in annual if v['year']==int(r['year']) and v['scenario']==key)
        assert abs(ref['gdp_level_bn']-float(r['gdp_level_bn']))<1e-8

def calibrate(paths,spec):
    update,start,alpha=market_update()
    base_equity,_=equity_paths('base',update,start,alpha)
    shock_equity,_=equity_paths('W',update,start,alpha)
    states={s:spending(v,spec,'explicit') for s,v in [('base',base_equity),('W',shock_equity)]}
    for q,s in list(paths):
        if s in states:
            paths[q,s].update({k:float(states[s].loc[q,k]) for k in STOCK_LEVELS})
    historical=states['base'].loc[:'2026Q3','wealth_all_saar_bn']
    return {str(q):float(v) for q,v in historical.items()}

def apply_trend(paths,spec,trend_rows):
    for r in trend_rows:
        if r['specification']!=spec:
            continue
        for s in ('base','W'):
            key=r['quarter'],s
            if key in paths:
                paths[key].update({k:float(r[k]) for k in SHOCK_LEVELS})
                paths[key]['capex_status']=r['capex_status']

def sensitivity(history,source,historical_wealth):
    variants=read('ai_investment_bridge_sensitivity.csv')
    experiments=[('center','center',1.),
        *[('investment_trend',v,1.) for v in dict.fromkeys(x['specification'] for x in variants) if v!='center'],
        ('wealth','wealth_low',1.),('wealth','wealth_high',1.),
        ('feedback','feedback_weak',.5),('feedback','feedback_strong',1.5)]
    names=('base','I','W','IW')
    rule=common_policies(names)
    output=[]
    for family,spec,feedback in experiments:
        paths={key:dict(value) for key,value in source.items()}
        wealth=historical_wealth
        share=1-WCAL['center']['domestic']
        if family=='investment_trend':
            apply_trend(paths,spec,variants)
        if family=='wealth':
            calibration=spec.removeprefix('wealth_')
            wealth=calibrate(paths,calibration)
            share=1-WCAL[calibration]['domestic']
        shock_inputs(paths,publish=False)
        q,_,channels,_,levels=build(history,paths,wealth,scenarios=names,policy_rows=rule,
                                    feedback_scale=feedback,stock_import_share=share,save_inputs=False)
        annual=list(annualize(levels))
        bridge=bridges(q,channels,annual,paths,names,publish=False)
        baseline={r['year']:r for r in bridge if r['scenario']=='base' and r['year']>=2026}
        first,last=baseline[2027],baseline[2028]
        share_slowdown=100*(first['ai_total_pp']-last['ai_total_pp'])/(first['gdp_calendar_pct']-last['gdp_calendar_pct'])
        cumulative=dict.fromkeys(names,0.)
        for row in sorted(bridge,key=lambda v:v['year']):
            y,s=row['year'],row['scenario']
            if y<2026:continue
            b=baseline[y]
            dl=row['gdp_level_bn']-b['gdp_level_bn']
            cumulative[s]+=dl
            output.append(dict(year=y,specification=spec,family=family,scenario='B' if s=='base' else s,
                gdp_calendar_pct=row['gdp_calendar_pct'],gdp_growth_diff_pp=row['gdp_calendar_pct']-b['gdp_calendar_pct'],
                gdp_level_bn=row['gdp_level_bn'],gdp_level_diff_bn=dl,gdp_level_diff_pct=100*dl/b['gdp_level_bn'],
                cumulative_real_output_diff_bn=cumulative[s],ai_real_bn=row['ai_real_bn'],
                ai_direct_pp=row['ai_direct_pp'],ai_wealth_pp=row['ai_wealth_pp'],ai_total_pp=row['ai_total_pp'],
                non_ai_pp=row['non_ai_pp'],ai_share_of_slowdown_2028_pct=share_slowdown))
    write('ai_gdp_sensitivity.csv',output)

if __name__=='__main__':
    h,paths,w=gdp_data(),aipaths(),wealth_history()
    stress(h,paths,w)
    sensitivity(h,paths,w)
    print('24 exact, nonnegative pressure paths and full-GDP sensitivity reruns completed.')
