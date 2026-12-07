"""Rebuild Q4 contribution and Q1 handoff diagnostics from frozen paths."""
from forecast import COMP, P, aggregate, aipaths, build, gdp_data, rate, read, wealth_history, write

COMPONENTS = (
    ('consumption', 'pce_pp'),
    ('fixed investment', 'fixed_pp'),
    ('inventory', 'inventory_pp'),
    ('government', 'government_pp'),
    ('net exports', 'net_exports_pp'),
    ('chain residual', 'chain_residual_pp'),
)

def index(rows, *keys):
    return {tuple(row[k] for k in keys): row for row in rows}

def bridge(old, new):
    q3, q4 = '2026Q3', '2026Q4'
    g = 'gdp_qoq_saar_pct'
    p = {'old_start_pct':float(old[q3][g]), 'old_end_pct':float(old[q4][g]),
         'new_start_pct':float(new[q3][g]), 'new_end_pct':float(new[q4][g])}
    rows = []
    for label, key in COMPONENTS:
        prior = float(old[q4][key])-float(old[q3][key])
        revised = float(new[q4][key])-float(new[q3][key])
        rows.append(dict(component=label, old_contribution_change_pp=prior,
                         new_contribution_change_pp=revised,
                         revision_to_change_pp=revised-prior, **p))
    for vintage in ('old','new'):
        assert abs(sum(r[f'{vintage}_contribution_change_pp'] for r in rows)-
                   (p[f'{vintage}_end_pct']-p[f'{vintage}_start_pct']))<1e-9
    write('q4_growth_bridge.csv',rows)
    attribution=[]
    for label, series in [('old',old),('new',new)]:
        dg=float(series[q4][g])-float(series[q3][g])
        ai=sum(float(series[q4][k])-float(series[q3][k]) for k in ('ai_direct_pp','ai_wealth_pp'))
        attribution.append(dict(vintage=label,q3_saar_pct=series[q3][g],q4_saar_pct=series[q4][g],
                    gdp_growth_change_pp=dg,ai_change_pp=ai,non_ai_change_pp=dg-ai,
                    ai_share_pct=100*ai/dg if dg else None))
    write('q4_ai_attribution_change.csv',attribution)

def comparison():
    oldq={r['quarter']:r for r in read('review_inputs/r3_quarterly_baseline.csv')}
    newq={r['quarter']:r for r in read('quarterly.csv') if r['scenario']=='base' and r['quarter'] in oldq}
    bridge(oldq,newq)
    rows=[]
    cases=(('quarter',oldq,newq,'gdp_qoq_saar_pct'),
           ('year',{r['year']:r for r in read('review_inputs/r3_annual_baseline.csv')},
            {r['year']:r for r in read('annual.csv') if r['scenario']=='base'},'gdp_calendar_pct'))
    for kind,old,new,key in cases:
        for period,a in old.items():
            b=new[period]
            rows.append(dict(period=period,period_type=kind,old_gdp_growth_pct=a[key],new_gdp_growth_pct=b[key],
                 revision_growth_pp=float(b[key])-float(a[key]),old_real_gdp_saar_bn=a['gdp_level_bn'],
                 new_real_gdp_saar_bn=b['gdp_level_bn']))
    write('r4_gdp_revision.csv',rows)

def overlap():
    history, paths, wealth = gdp_data(), aipaths(), wealth_history()
    published=read('expenditure.csv')
    r3=read('review_inputs/r3_expenditure_bridge.csv')
    runs = [
        ('published_R3', [r for r in r3 if r['scenario']=='base']),
        ('revised_R4', [r for r in published if r['scenario']=='base']),
    ]
    old_rates={r['component']:float(r['growth_saar_pct']) for r in read('review_inputs/r3_nowcast.csv')}
    for label,override in [('old_anchor_old_handoff',old_rates),('new_anchor_old_handoff',None)]:
        q,items,_,_,_=build(history,paths,wealth,scenarios=('base',),forecast_only=True,save_inputs=False,
                            apply_overlap=False,nowcast_override=override)
        runs.append((label,items))
        if label=='old_anchor_old_handoff':
            assert abs(q[0]['gdp_qoq_saar_pct']-1.423073191)<1e-8
    for strength in (0.5,1.0):
        _,items,_,_,_=build(history,paths,wealth,scenarios=('base',),forecast_only=True,
                           save_inputs=False,overlap_weight_override={key:strength for key in P['q1_overlap_weights']})
        runs.append((f'overlap_weight_{strength:g}',items))
    periods=('2026Q3','2026Q4','2027Q1','2027Q2','2027Q3','2027Q4')
    output=[]
    historical_prior, historical_actual=history[-2:]
    levels={k:historical_actual[k+'_real_bn'] for k in COMP}
    price={k:(historical_prior[k+'_nominal_bn']/historical_prior[k+'_real_bn'] if k!='inventory'
              else historical_prior['gdp_nominal_bn']/historical_prior['gdp_level_bn']) for k in COMP}
    historical_prior={**historical_prior,**{k+'_price':v for k,v in price.items()}}
    historical_model=rate(aggregate(historical_prior,levels,price)[0],historical_prior['gdp_level_bn'])
    output.append(dict(case='historical_Q3_comparison',quarter='2026Q3',component='GDP_model',
                       real_saar_bn=None,growth_saar_pct=historical_model,contribution_pp=None))
    for name,rows in runs:
        groups=index(rows,'quarter','component')
        for period in periods:
            items=[groups[(period,k)] for k in COMP if (period,k) in groups]
            if len(items)!=len(COMP) or period=='2026Q3':
                continue
            contributions={item['component']:float(item['contribution_pp']) for item in items}
            output.extend((
                dict(case=name,quarter=period,component='GDP',real_saar_bn=None,
                     growth_saar_pct=sum(contributions.values()),contribution_pp=None),
                dict(case=name,quarter=period,component='net_exports',real_saar_bn=None,
                     growth_saar_pct=None,contribution_pp=contributions['exports']+contributions['imports']),
            ))
        for row in rows:
            if row['quarter'] not in periods:continue
            output.append(dict(case=name,quarter=row['quarter'],component=row['component'],
                 real_saar_bn=row['real_bn'],growth_saar_pct=row['growth_saar_pct'],contribution_pp=row['contribution_pp']))
    write('q4_q1_handoff_comparison.csv',output)

if __name__=='__main__':
    comparison()
    overlap()
    print('Complete Q3-to-Q4 expenditure bridge and same-model overlap comparisons rebuilt.')
