"""Conditional holdout diagnostic, not a causal MPC re-estimation."""
import csv
from pathlib import Path
import tempfile
import numpy as np
from reproduce_prior import unpack
from model import DATA, P, out, read_series

def hansen_hac(X,error,lags=4):
    Z=X*error[:,None]
    S=Z.T@Z
    for j in range(1,lags+1):
        lagged=Z[j:].T@Z[:-j]
        S+=(1-j/(lags+1))*(lagged+lagged.T)
    inverse=np.linalg.pinv(X.T@X)
    return np.sqrt(np.maximum(np.diag(inverse@S@inverse),0))

def main():
    with tempfile.TemporaryDirectory() as tmp:
        unpack(Path(tmp))
        h=Path(tmp)/'raw_wealth'
        wealth=read_series(h/'equity_revaluation_fred.csv','BOGZ1FR153064475Q',1000)
        price=read_series(h/'DPCERD3Q086SBEA.csv','DPCERD3Q086SBEA',100)
    c=read_series(DATA/'macro/PCECC96.csv','PCECC96')
    i=read_series(DATA/'macro/DPIC96.csv','DPIC96')
    house=read_series(DATA/'macro/HNOREMV.csv','HNOREMV',1000)
    rate=read_series(DATA/'macro/FEDFUNDS.csv','FEDFUNDS')
    dates=sorted(set(c)&set(i)&set(house)&set(wealth)&set(price))
    assert dates[0]=='1988-01-01'
    r=[]
    weights=P['center']['weights']
    for t,d in enumerate(dates):
        if t<len(weights):continue
        last=dates[t-1]; prior=dates[t-2]
        c0=c[last]
        def qrate(day):
            y,m,_=map(int,day.split('-'))
            return sum(rate[f'{y}-{j:02d}-01'] for j in (m,m+1,m+2))/3
        wage=(i[d]-i[last])/c0
        residence=(house[d]/price[d]-house[last]/price[last])/c0
        exposure=sum(w*wealth[dates[t-j]]/price[dates[t-j]] for j,w in enumerate(weights)) / c0
        r.append((d,(c[d]-c0)/c0,1,wage,residence,(qrate(d)-qrate(last))/100,
                  (c0-c[prior])/c[prior],exposure))
    y=np.array([v[1] for v in r])
    x=np.array([v[2:] for v in r])
    train=np.array([v[0]<'2015-01-01' for v in r])
    test=~train
    pandemic=np.array(['2020-04-01'<=v[0]<='2021-04-01' for v in r])
    predictions={}; metrics=[]
    for spec in ('controls','free_mpc','calibration_1_5_pct'):
        design=x if spec=='free_mpc' else x[:,:-1]
        offset=(P['center']['mpc']*P['listed_resident_share_history']*x[:,-1]
                if spec=='calibration_1_5_pct' else np.zeros(len(r)))
        b=np.linalg.lstsq(design[train],(y-offset)[train],rcond=None)[0]
        fitted=design@b+offset
        predictions[spec]=fitted
        se=hansen_hac(design[train],(y-fitted)[train])
        for name,flag in [('train',train),('holdout',test),('holdout_ex_covid',test&~pandemic),
                          ('2022_riskoff',np.array([v[0].startswith('2022') for v in r])),
                          ('2023_26_recovery',np.array([v[0]>='2023-01-01' for v in r]))]:
            errors=(y-fitted)[flag]*100
            metrics.append(dict(model=spec,window=name,n=int(sum(flag)),rmse_pp=float(np.sqrt(np.mean(errors**2))),
               mae_pp=float(np.mean(abs(errors))),valuation_beta=float(b[-1]) if spec=='free_mpc' else '',
               hac4_se=float(se[-1]) if spec=='free_mpc' else '',mean_error_pp=float(np.mean(errors))))
    out('backtest_summary.csv',metrics)
    out('backtest_quarters.csv',[dict(date=v[0],sample='train' if train[j] else 'holdout',
        pce_growth_pct=y[j]*100,valuation_regressor=v[-1],
        **{k:value[j]*100 for k,value in predictions.items()}) for j,v in enumerate(r)])
    for row in metrics:
        print(row)

if __name__=='__main__': main()
