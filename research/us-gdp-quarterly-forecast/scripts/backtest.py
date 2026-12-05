"""Expanding-origin benchmarks, with no values after the origin in regressors."""
from collections import defaultdict
from statistics import mean
import numpy as np

from forecast import COMP, FLOW, P, ar, fitted, rate, factor, aggregate, series, write

HORIZONS=(1,2,4,8,13)

def evaluate(history):
    full=series(history,{})
    dates=[r['quarter'] for r in history]
    output=[]
    for origin in range(15,len(history)-1):
        end=dates[origin]
        if end<'2010Q1':continue
        r={k:v[:origin] for k,v in full.items()}
        predicted={k:v[-2:].copy() for k,v in r.items()}
        coeff={k:fitted(r,k,dates[1:origin+1],True) for k in (*FLOW,'income','gdp')}
        y=history[origin].copy()
        prices={k:y[k+'_nominal_bn']/y[k+'_real_bn'] if k!='inventory'
                else y['gdp_nominal_bn']/y['gdp_level_bn'] for k in COMP}
        y.update({k+'_price':v for k,v in prices.items()})
        trend=mean(np.clip(r['gdp'][-32:],-12,12))
        for h in range(1,min(max(HORIZONS),len(history)-1-origin)+1):
            old_level=y['gdp_level_bn']
            x={}
            lag_income=predicted['income'][-1]
            for k in (*FLOW,'gdp','income'):
                path=predicted[k]
                g=ar(coeff[k],path[-1],path[-2],lag_income)
                if k in FLOW:
                    g=.38*g+.62*P['long_run_saar'][k]
                    x[k]=y[k+'_real_bn']*factor(np.clip(g,*P['bounds_saar'][k]))
                path.append(g)
            target=P['inventory_target_share']*old_level
            x['inventory']=target+P['forecast_inventory_reversion']*(y['inventory_real_bn']-target)
            level,nominal,nominal_gdp,_,_=aggregate(y,x,prices)
            y.update({k+'_real_bn':v for k,v in x.items()})
            y.update(gdp_level_bn=level,gdp_nominal_bn=nominal_gdp)
            if h in HORIZONS:
                observed=full['gdp'][origin+h-1]
                for name,g in [('components',rate(level,old_level)),('gdp_ar',predicted['gdp'][-1]),('mean32',trend)]:
                    output.append(dict(origin=end,target=dates[origin+h],horizon=h,model=name,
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

def intervals(q,errors):
    selected={}
    for h in HORIZONS:
        v=[r['error_pp'] for r in errors if r['model']=='components' and r['horizon']==h]
        selected[h]=np.quantile(v,[.1,.9])-np.median(v)
    for row in q:
        if row['status']=='actual' or row['scenario']!='base': continue
        h=4*(int(row['quarter'][:4])-2026)+int(row['quarter'][-1])-3
        g=row['gdp_qoq_saar_pct']
        row['stat80_lower_pct']=g+float(np.interp(h,HORIZONS,[selected[k][0] for k in HORIZONS]))
        row['stat80_upper_pct']=g+float(np.interp(h,HORIZONS,[selected[k][1] for k in HORIZONS]))
    # Report pointwise bands separately from joint uncertainty. Consecutive
    # residual blocks retain cross-quarter dependence in calendar-year paths.
    base=[r for r in q if r['scenario']=='base']
    ref={r['quarter']:r['gdp_level_bn'] for r in base}
    forecast=[r for r in base if r['status']!='actual']
    matched=sorted((r['target'],r['error_pp']) for r in errors if r['model']=='components' and r['horizon']==1)
    yearly=defaultdict(list)
    for j in range(len(matched)-len(forecast)+1):
        levels={k:v for k,v in ref.items() if k<'2026Q4'}
        last=levels['2026Q3']
        for row,(_,error) in zip(forecast,matched[j:j+len(forecast)]):
            g=max(-95.,row['gdp_qoq_saar_pct']+error)
            last*=factor(g)
            levels[row['quarter']]=last
        for year in range(2026,2030):
            a=mean(levels[f'{year}Q{i}'] for i in range(1,5))
            b=mean(levels[f'{year-1}Q{i}'] for i in range(1,5))
            yearly[year].append(rate(a,b,1))
    summaries=[]
    for y,x in yearly.items():
        a=mean(ref[f'{y}Q{i}'] for i in range(1,5))
        b=mean(ref[f'{y-1}Q{i}'] for i in range(1,5))
        central=rate(a,b,1)
        lower,median,upper=np.quantile(x,[.1,.5,.9])
        summaries.append(dict(year=y,blocks=len(x),central_pct=central,
            calendar_p10_pct=central+lower-median,calendar_p90_pct=central+upper-median,
            raw_p10_pct=lower,raw_median_pct=median,raw_p90_pct=upper))
    write('annual_intervals.csv',summaries)
