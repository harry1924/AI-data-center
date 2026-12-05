"""Verify walk-forward diagnostics and historically dependent annual error paths."""
from math import floor, fsum, sqrt
from pathlib import Path
from statistics import mean
import sys

from check_annual import read
from check_shocks import near

data=Path(sys.argv[1])
errors=[r for r in read(data/'model_backtest.csv') if r['model']=='components']
walk=read(data/'model_band_walk_forward.csv')
summary=read(data/'model_band_coverage.csv')
annual=read(data/'annual_intervals.csv')
dependence=read(data/'model_error_dependence.csv')
gdp=[r for r in read(data/'quarterly.csv') if r['scenario']=='base']

def pct(values,p):
    values=sorted(values)
    at=(len(values)-1)*p
    lo=floor(at)
    return values[lo]+(values[min(lo+1,len(values)-1)]-values[lo])*(at-lo)

for row in walk:
    training=[r for r in errors if r['horizon']==row['horizon'] and r['target']<=row['origin']]
    assert len(training)==int(row['calibration_n']) and len(training)>=12
    assert max(r['target'] for r in training)==row['last_calibration_target'] <= row['origin']
    same=next(r for r in errors if all(row[k]==r[k] for k in ('origin','horizon','target')))
    errs=[float(r['error_pp']) for r in training]
    baseline=float(same['predicted_saar_pct'])
    actual=float(same['actual_saar_pct'])
    lo,mid,hi=(pct(errs,p) for p in (.1,.5,.9))
    for key,e in [('bias_adjustment_pp',mid),('adjusted_forecast_pct',baseline+mid),('lower_pct',baseline+lo),
                  ('upper_pct',baseline+hi),('width_pp',hi-lo),('covered',int(baseline+lo<=actual<=baseline+hi))]:
        near(row[key],e,(row['origin'],row['horizon'],key))
for row in summary:
    group=[r for r in walk if r['horizon']==row['horizon'] and (
        row['sample']=='all' or ('2020Q1'<=r['target']<='2021Q4')==(row['sample']=='pandemic'))]
    assert len(group)==int(row['n'])
    near(row['coverage_pct'],100*mean(int(r['covered']) for r in group),(row['horizon'],row['sample']))
    near(row['mean_width_pp'],mean(float(r['width_pp']) for r in group),(row['horizon'],row['sample']))
print('Walk-forward latest-vintage coverage:',len(walk),'rows and', len(summary),'summary groups independently rebuilt')
one=sorted((r['target'],float(r['error_pp'])) for r in errors if r['horizon']=='1')
ys={r['quarter']:float(r['gdp_level_bn']) for r in gdp if r['status']=='actual'}
fut=[r for r in gdp if r['status']!='actual']
groups={y:[] for y in range(2026,2030)}
for i in range(len(one)-len(fut)+1):
    current=ys['2026Q3']
    proj=dict(ys)
    for r,(_,e) in zip(fut,one[i:i+len(fut)]):
        current*=pow(1+max(-95,float(r['gdp_qoq_saar_pct'])+e)/100,.25)
        proj[r['quarter']]=current
    for y,v in groups.items():
        def level(year):
            return fsum(proj[f'{year}Q{i}'] for i in range(1,5))/4
        v.append(100*(level(y)/level(y-1)-1))
for row in annual:
    rates=groups[int(row['year'])]
    assert len(rates)==int(row['blocks'])
    for key,p in [('raw_p10_pct',.1),('raw_median_pct',.5),('raw_p90_pct',.9)]:
        near(row[key],pct(rates,p),(row['year'],key))
for row in dependence:
    lag=int(row['lag'])
    xs,ys=zip(*[(a[1],b[1]) for a,b in zip(one,one[lag:])])
    assert len(xs)==int(row['paired_n'])
    xx=[x-mean(xs) for x in xs]
    yy=[y-mean(ys) for y in ys]
    corr=fsum(a*b for a,b in zip(xx,yy))/sqrt(fsum(a*a for a in xx)*fsum(b*b for b in yy))
    near(row['pearson_r'],corr,(lag,'dependence'))
print('Contiguous historical residual blocks:',len(rates),'for each of four years;',len(dependence),'correlations rebuilt.')
