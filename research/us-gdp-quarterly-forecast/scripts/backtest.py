"""Recursive full expenditure engine with locked, nonrealized future inputs."""
from collections import defaultdict
from statistics import mean
import numpy as np

from forecast import AI, COMP, P, build, date_step, factor, rate, write

HORIZONS=(1,2,4,8,13)
NEUTRAL_POLICY=dict(funds=2.9,real_10y=1.75,hy_spread=3.,dollar_index=100.,wti=70.,
                    external_growth=2.4,housing_growth=2.,tariff_rate=10.,fiscal_purchases=0.,
                    fiscal_income=0.,investment_incentive=0.)
# Lock this recipe in every origin. It is a proxy for missing historical
# policy/market paths, not the published 2026 policy assumptions replayed.

def ar1(samples):
    x=np.array(samples[:-1])
    y=np.array(samples[1:])
    return np.linalg.lstsq(np.column_stack([np.ones(len(x)),x]),y,rcond=None)[0]

def evaluate(history,paths,wealth):
    output=[]
    for origin_ix in range(15,len(history)-1):
        train=history[:origin_ix+1]
        origin=train[-1]['quarter']
        if origin<P['backtest_start']:continue
        horizon=min(max(HORIZONS),len(history)-1-origin_ix)
        anchor=paths.get((origin,'base'),{})
        # Lifetime trend rule from origin holdings. Historical AI investment
        # proxy starts post-2021, and is omitted before the opening anchor.
        origin_row={**{f'ai_{k}_bn':0. for k in AI},'ai_import_bn':0.,
                    'wealth_ai_saar_bn':0.,'wealth_all_saar_bn':wealth.get(origin,0.),**anchor}
        future={(origin,'base'):origin_row}
        rules=[]
        for h in range(1,horizon+1):
            q=date_step(origin,h)
            rules.append(dict(quarter=q,scenario='base',**NEUTRAL_POLICY))
            row=origin_row.copy()
            for k in AI:
                key=f'ai_{k}_bn'
                row[key]*=factor(P['long_run_saar'][k])**h
            row['ai_import_bn']*=factor(P['long_run_saar']['imports'])**h
            # Flat real support conditional on the opening consumption stock.
            # No subsequently observed equity prices enter the forecast.
            future[q,'base']=row
        predictions,_,_,_,_=build(train,future,wealth,scenarios=('base',),policy_rows=rules,
                                  forecast_only=True,horizon=horizon,rolling=True)
        samples=[rate(b['gdp_level_bn'],a['gdp_level_bn']) for a,b in zip(train,train[1:])]
        intercept,persist=ar1(np.clip(samples,-12,12))
        prediction=samples[-1]
        trend=mean(np.clip(samples[-32:],-12,12))
        for h, row in enumerate(predictions,1):
            prediction=intercept+persist*prediction
            if h not in HORIZONS:continue
            observed=rate(history[origin_ix+h]['gdp_level_bn'],history[origin_ix+h-1]['gdp_level_bn'])
            for name,g in [('components',row['gdp_qoq_saar_pct']),('gdp_ar',prediction),('mean32',trend)]:
                output.append(dict(origin=origin,target=row['quarter'],horizon=h,model=name,
                                   actual_saar_pct=observed,predicted_saar_pct=g,error_pp=observed-g))
    write('model_backtest.csv',output)
    grouped=defaultdict(list)
    for row in output:
        seg='pandemic' if '2020Q1'<=row['target']<='2021Q4' else 'without_pandemic'
        for period in ('all',seg):
            grouped[row['model'],row['horizon'],period].append(row['error_pp'])
    write('model_backtest_summary.csv',[
        dict(model=model,horizon=h,period=period,n=len(values),mae_pp=mean(map(abs,values)),
             rmse_pp=np.sqrt(mean(v*v for v in values)),bias_pp=mean(values))
        for (model,h,period),values in sorted(grouped.items())])
    return output

def walk_forward(errors):
    output=[]
    for row in errors:
        if row['model']!='components': continue
        used=[r for r in errors if r['model']=='components' and r['horizon']==row['horizon']
              and r['target']<=row['origin']]
        if len(used)<12: continue
        low,mid,high=np.quantile([r['error_pp'] for r in used],[.1,.5,.9])
        p=row['predicted_saar_pct']+mid
        actual=row['actual_saar_pct']
        output.append(dict(origin=row['origin'],target=row['target'],horizon=row['horizon'],
            calibration_n=len(used),last_calibration_target=max(r['target'] for r in used),
            bias_adjustment_pp=mid,adjusted_forecast_pct=p,lower_pct=p+low-mid,upper_pct=p+high-mid,
            actual_pct=actual,covered=int(p+low-mid<=actual<=p+high-mid),width_pp=high-low))
    write('model_band_walk_forward.csv',output)
    grouped=defaultdict(list)
    for row in output:
        seg='pandemic' if '2020Q1'<=row['target']<='2021Q4' else 'without_pandemic'
        for g in ('all',seg):
            grouped[row['horizon'],g].append(row)
    write('model_band_coverage.csv',[
        dict(horizon=h,sample=group,n=len(rows),coverage_pct=100*mean(r['covered'] for r in rows),
             mean_width_pp=mean(r['width_pp'] for r in rows)) for (h,group),rows in sorted(grouped.items())])

def intervals(q,errors):
    walk_forward(errors)
    selected={}
    for h in HORIZONS:
        v=[r['error_pp'] for r in errors if r['model']=='components' and r['horizon']==h]
        # Raw historical miss magnitudes separately below and above zero.
        # This is a display band, with neither forecast recentering nor
        # a claim of an estimated probability of covering a future quarter.
        lo,hi=np.quantile(v,[.1,.9])
        selected[h]=(min(lo,0.),max(hi,0.))
    for row in q:
        if row['status']=='actual' or row['scenario']!='base':continue
        h=4*(int(row['quarter'][:4])-2026)+int(row['quarter'][-1])-3
        g=row['gdp_qoq_saar_pct']
        row['hist_error_band_lower_pct']=g+float(np.interp(h,HORIZONS,[selected[k][0] for k in HORIZONS]))
        row['hist_error_band_upper_pct']=g+float(np.interp(h,HORIZONS,[selected[k][1] for k in HORIZONS]))
    base=[r for r in q if r['scenario']=='base']
    ref={r['quarter']:r['gdp_level_bn'] for r in base}
    forecast=[r for r in base if r['status']!='actual']
    matched=sorted((r['target'],r['error_pp']) for r in errors if r['model']=='components' and r['horizon']==1)
    yearly=defaultdict(list)
    for j in range(len(matched)-len(forecast)+1):
        levels={k:v for k,v in ref.items() if k<'2026Q4'}
        last=levels['2026Q3']
        for row,(_,error) in zip(forecast,matched[j:j+len(forecast)]):
            last*=factor(max(-95.,row['gdp_qoq_saar_pct']+error))
            levels[row['quarter']]=last
        for y in range(2026,2030):
            a=mean(levels[f'{y}Q{i}'] for i in range(1,5))
            b=mean(levels[f'{y-1}Q{i}'] for i in range(1,5))
            yearly[y].append(rate(a,b,1))
    summaries=[]
    for y,x in yearly.items():
        a=mean(ref[f'{y}Q{i}'] for i in range(1,5))
        b=mean(ref[f'{y-1}Q{i}'] for i in range(1,5))
        central=rate(a,b,1)
        lower,median,upper=np.quantile(x,[.1,.5,.9])
        summaries.append(dict(year=y,blocks=len(x),central_pct=central,
            hist_error_band_lower_pct=min(central,lower),hist_error_band_upper_pct=max(central,upper),
            raw_p10_pct=lower,raw_median_pct=median,raw_p90_pct=upper))
    write('annual_intervals.csv',summaries)
    errors_1=np.array([r[1] for r in matched])
    write('model_error_dependence.csv',[dict(lag=h,paired_n=len(errors_1)-h,
          pearson_r=np.corrcoef(errors_1[:-h],errors_1[h:])[0,1]) for h in (1,2,4,8,12)])
