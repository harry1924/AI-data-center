"""Single-path AI accounting and isolated counterfactuals."""
from statistics import mean
from forecast import (AI, P, SCENARIOS, aipaths, annualize, build, date_step, gdp_data,
                      policies, q4_choices, rate, read, wealth_history, write)

SHOCKS=('B','I','W','IW')
WEIGHTS=(.25,.50,.75,1.,.75,.50,.25)
ASSET_LEVELS=tuple(f'ai_{k}_bn' for k in AI)
SHOCK_LEVELS=(*ASSET_LEVELS,'ai_import_bn','ai_nominal_total_bn')
STOCK_LEVELS=('wealth_ai_saar_bn','wealth_all_saar_bn')
CONTRIBUTIONS=('ai_direct_pp','ai_wealth_pp','non_ai_pp')

def real_ai(row):
    return sum(row[k] for k in ASSET_LEVELS)

def shock_inputs(paths, publish=True):
    def year_total(y):
        return sum(real_ai(paths[f'{y}Q{i}','base']) for i in range(1,5))
    y0,y1=year_total(2026),year_total(2027)
    weights=[min(i/4,1.) for i in range(13)]
    quarters=[date_step('2026Q4',i) for i in range(13)]
    scale=.10*y0/sum(weights[i]*real_ai(paths[q,'base']) for i,q in enumerate(quarters) if q.startswith('2027'))
    assert 0<scale<1
    rows=[]
    for t,q in enumerate(quarters):
        b=paths[q,'base']
        w=paths[q,'W']
        if t==0:
            for k in STOCK_LEVELS: assert abs(w[k]-b[k])<1e-9
        wedge=scale*weights[t]
        for s in ('I','W','IW'):
            target=dict(b)
            if 'I' in s:
                target.update({k:b[k]*(1-wedge) for k in SHOCK_LEVELS})
            if 'W' in s:
                target.update({k:w[k] for k in STOCK_LEVELS})
            paths[q,s]=target
            rows.append(dict(quarter=q,scenario=s,investment_proportional_wedge=wedge if 'I'in s else 0,
                             ai_real_bn=real_ai(target),**{k:target[k] for k in (*SHOCK_LEVELS,*STOCK_LEVELS)}))
        rows.append(dict(quarter=q,scenario='B',investment_proportional_wedge=0,ai_real_bn=real_ai(b),
                         **{k:b[k] for k in (*SHOCK_LEVELS,*STOCK_LEVELS)}))
    assert abs((sum(real_ai(paths[f'2027Q{i}','I']) for i in range(1,5))-y1)/y0+.1)<1e-12
    if publish: write('ai_shock_inputs.csv',rows)

def bridges(qdata,details,annual,paths,selected=SCENARIOS,publish=True):
    all_base={r['quarter']:r for r in qdata if r['scenario']=='base'}
    all_q={(r['quarter'],r['scenario']):r for r in qdata}
    component={(r['quarter'],r['scenario']):r for r in details}
    lookup=lambda q,s: all_q.get((q,s),all_base.get(q))
    keygrowth='gdp_qoq_saar_pct'
    records=[]; years=[]
    for s in selected:
        prev_result={}
        for q in (date_step('2022Q1',i) for i in range(32)):
            row=lookup(q,s)
            if row['status']=='actual' and s!='base': continue
            path=paths[q,s]
            lagq=date_step(q,-4)
            lag=paths.get((lagq,s),paths.get((lagq,'base')))
            last=paths.get((date_step(q,-1),s),paths.get((date_step(q,-1),'base')))
            gross=component[q,s]
            ai=row['ai_direct_pp']+row['ai_wealth_pp'] if row['ai_direct_pp'] is not None else None
            d=dict(quarter=q,scenario=s,status=row['status'],ai_estimate_status=path['capex_status'],version=P['version'],
                gdp_qoq_saar_pct=row[keygrowth],gdp_level_bn=row['gdp_level_bn'],
                ai_direct_pp=row['ai_direct_pp'],ai_wealth_pp=row['ai_wealth_pp'],ai_total_pp=ai,
                non_ai_pp=row['non_ai_pp'],ai_investment_gross_pp=gross['ai_investment_gross_pp'],
                ai_import_pp=gross['ai_import_pp'],ai_real_bn=real_ai(path),ai_nominal_bn=path['ai_nominal_total_bn'])
            for label,prior in [('yoy',lag),('qoq_saar',last)]:
                power=1 if label=='yoy' else 4
                d[f'ai_real_{label}_pct']=rate(real_ai(path),real_ai(prior),power) if prior else None
                d[f'ai_nominal_{label}_pct']=rate(path['ai_nominal_total_bn'],prior['ai_nominal_total_bn'],power) if prior else None
            comparisons(d,prev_result.get(date_step(q,-1)),keygrowth,'qoq')
            comparisons(d,prev_result.get(lagq),keygrowth,'yoy')
            records.append(d);prev_result[q]=d
        previous={}
        for r in annual:
            if r['scenario']!=s or r['year']<2022:continue
            y=r['year']
            q_window=[date_step(f'{y}Q1',i) for i in range(-3,4)]
            denominator=mean(lookup(f'{y-1}Q{i}',s)['gdp_level_bn'] for i in range(1,5))
            contrib={k:None for k in CONTRIBUTIONS}
            if all(lookup(q,s)[k] is not None for k in CONTRIBUTIONS for q in q_window):
                contrib={}
                for k in CONTRIBUTIONS:
                    total=0.
                    for q,weight in zip(q_window,WEIGHTS):
                        before=lookup(date_step(q,-1),s)['gdp_level_bn']
                        curr=lookup(q,s)
                        ratio=curr['gdp_level_bn']/before
                        total+=weight*before*curr[k]/(ratio**3+ratio**2+ratio+1)
                    contrib[k]=total/denominator
                assert abs(sum(contrib.values())-r['gdp_calendar_pct'])<1e-9
            p=[paths.get((f'{y}Q{i}',s),paths.get((f'{y}Q{i}','base'))) for i in range(1,5)]
            d={**r,**contrib,'version':P['version'],'ai_total_pp':None,'ai_real_bn':mean(map(real_ai,p)),
               'ai_nominal_bn':mean(x['ai_nominal_total_bn'] for x in p)}
            old=previous.get(y-1)
            if old:
                d['ai_real_yoy_pct']=rate(d['ai_real_bn'],old['ai_real_bn'],1)
                d['ai_nominal_yoy_pct']=rate(d['ai_nominal_bn'],old['ai_nominal_bn'],1)
            else:
                d['ai_real_yoy_pct']=d['ai_nominal_yoy_pct']=None
            if contrib['ai_direct_pp'] is not None:
                d['ai_total_pp']=contrib['ai_direct_pp']+contrib['ai_wealth_pp']
            comparisons(d,old,'gdp_calendar_pct','yoy')
            previous[y]=d;years.append(d)
    if publish:
        write('quarterly_ai_bridge.csv',records)
        write('annual_ai_bridge.csv',years)
    return years

def comparisons(row,prev,gdp,label):
    for k in ('ai_direct_pp','ai_wealth_pp','ai_total_pp','non_ai_pp',gdp):
        valid=prev and prev[k] is not None and row[k] is not None
        row[f'{label}_change_{k}']=row[k]-prev[k] if valid else None
    g=row[f'{label}_change_{gdp}']
    a=row[f'{label}_change_ai_total_pp']
    row[f'{label}_ai_share_of_gdp_change_pct']=100*a/g if g and a is not None else None

def shock_results(rows,period,metric):
    output=[]; shp=[]
    grouped={r[period]:{} for r in rows if r['status']!='actual'}
    for r in rows:
        if r['status']=='actual':continue
        grouped[r[period]]['B' if r['scenario']=='base' else r['scenario']]=r
    cumulative=dict.fromkeys(SHOCKS,0.)
    for time,group in sorted(grouped.items()):
        b=group['B']
        differences={}
        for s in SHOCKS:
            r=group[s]
            dl=r['gdp_level_bn']-b['gdp_level_bn']
            dg=r[metric]-b[metric]
            cumulative[s]+=dl/(4 if period=='quarter' else 1)
            output.append({period:time,'scenario':s,'status':r['status'],metric:r[metric],
                           'gdp_level_bn':r['gdp_level_bn'],'gdp_growth_diff_pp':dg,
                           'gdp_level_diff_bn':dl,'gdp_level_diff_pct':100*dl/b['gdp_level_bn'],
                           'cumulative_real_output_diff_bn':cumulative[s]})
            differences[s]=(dg,dl,100*dl/b['gdp_level_bn'])
        for i,k in enumerate(('growth_pp','level_real_bn_saar','level_pct')):
            first,second,joint=(differences[s][i] for s in ('I','W','IW'))
            inv=(first+joint-second)/2
            wea=(second+joint-first)/2
            assert abs(inv+wea-joint)<1e-10
            shp.append({period:time,'metric':k,'I_diff':first,'W_diff':second,'IW_diff':joint,
                        'interaction':joint-first-second,'shapley_I':inv,'shapley_W':wea})
    write(f'ai_shock_{"quarterly" if period=="quarter" else "annual"}.csv',output)
    write(f'ai_shapley_{"quarterly" if period=="quarter" else "annual"}.csv',shp)

def housing_comparisons(history,paths,wealth,baseline):
    base={r['quarter']:r for r in baseline if r['scenario']=='base' and r['status']!='actual'}
    qs=[]; ar=[]
    for name,spec,case in [('baseline','central','baseline'),('off','off','baseline'),
                           ('flat','central','flat'),('price_up5','central','up'),('price_down5','central','down')]:
        if name=='baseline': continue
        q,_,_,diag,lev=build(history,paths,wealth,scenarios=('base',),forecast_only=True,
                              housing_spec=spec,housing_case=case)
        for row,m in zip(q,diag):
            b=base[row['quarter']]
            qs.append(dict(quarter=row['quarter'],scenario=name,gdp_qoq_saar_pct=row['gdp_qoq_saar_pct'],
                gdp_growth_diff_pp=row['gdp_qoq_saar_pct']-b['gdp_qoq_saar_pct'],gdp_level_bn=row['gdp_level_bn'],
                gdp_level_diff_bn=row['gdp_level_bn']-b['gdp_level_bn'],housing_pce_saar_bn=m['housing_pce_saar_bn']))
        baselev={r['quarter']:r['gdp_level_bn'] for r in baseline if r['scenario']=='base'}
        ba={x['year']:x for x in annualize({'base':baselev})}
        for r in annualize(lev):
            if r['year']>=2026:
                ar.append(dict(year=r['year'],scenario=name,gdp_calendar_pct=r['gdp_calendar_pct'],
                    gdp_growth_diff_pp=r['gdp_calendar_pct']-ba[r['year']]['gdp_calendar_pct'],
                    gdp_level_diff_bn=r['gdp_level_bn']-ba[r['year']]['gdp_level_bn']))
    write('housing_sensitivity_quarterly.csv',qs)
    write('housing_sensitivity_annual.csv',ar)

def compare_old(q,annual,bridge):
    oldq={r['quarter']:r for r in read('review_inputs/previous_gdp_quarterly.csv')}
    olda={int(r['year']):r for r in read('review_inputs/previous_gdp_annual.csv')}
    output=[]
    for body,old,period,key in [(q,oldq,'quarter','gdp_qoq_saar_pct'),(annual,olda,'year','gdp_calendar_pct')]:
        for r in body:
            x=r[period]
            if r['scenario']!='base' or x not in old:continue
            prev=old[x]
            output.append(dict(period=x,metric=key,old_pct=float(prev[key]),new_pct=r[key],
                               difference_pp=r[key]-float(prev[key])))
    write('revision_gdp_comparison.csv',output)
    old_bridge={int(r['year']):r for r in read('review_inputs/previous_ai_annual.csv')}
    qold={r['quarter']:r for r in read('review_inputs/previous_gdp_quarterly.csv')}
    newq=[r for r in q if r['scenario']=='base' and r['quarter'] in qold]
    records=[]
    for r in bridge:
        if r['scenario']!='base' or r['year'] not in old_bridge: continue
        b=old_bridge[r['year']]
        for k in (*CONTRIBUTIONS,'ai_total_pp'):
            records.append(dict(period=r['year'],series=k,old_pp=float(b[k]),new_pp=r[k],change_pp=r[k]-float(b[k])))
    for r in newq:
        b=qold[r['quarter']]
        if r['ai_direct_pp'] is None or not b['ai_direct_pp']:continue
        for k in CONTRIBUTIONS:
            records.append(dict(period=r['quarter'],series=k,old_pp=float(b[k]),new_pp=r[k],change_pp=r[k]-float(b[k])))
    write('revision_ai_comparison.csv',records)

def run():
    from backtest import evaluate, intervals
    history=gdp_data()
    wealth=wealth_history()
    paths=aipaths()
    shock_inputs(paths)
    rule=list(policies())
    same=[dict(r,scenario=s) for r in rule if r['scenario']=='base' for s in ('I','W','IW')]
    q,d,c,diag,levels=build(history,paths,wealth,scenarios=(*SCENARIOS,'I','W','IW'),policy_rows=rule+same)
    q4_choices(history[-1])
    errors=evaluate(history,paths,wealth)
    intervals(q,errors)
    annual=list(annualize(levels))
    prior=q
    q=[r for r in q if r['scenario'] in SCENARIOS]
    a=[r for r in annual if r['scenario'] in SCENARIOS]
    g=[r for r in c if r['scenario'] in SCENARIOS]
    write('quarterly.csv',q)
    write('annual.csv',a)
    write('expenditure.csv',[r for r in d if r['scenario'] in SCENARIOS])
    write('ai_decomposition.csv',g)
    write('macro_consistency.csv',[r for r in diag if r['scenario'] in SCENARIOS])
    write('ai_shock_feedback.csv',[r for r in diag if r['scenario'] in ('base','I','W','IW')])
    bridge=bridges(q,g,a,paths)
    for records,period,metric in [(prior,'quarter','gdp_qoq_saar_pct'),(annual,'year','gdp_calendar_pct')]:
        shock_results([r for r in records if r['scenario'] in ('base','I','W','IW')],period,metric)
    housing_comparisons(history,paths,wealth,q)
    compare_old(q,a,bridge)
    print(f'Forecast and co-path accounting built: {len(q)} quarterly rows; tracked {len(g)} AI quarters.')
