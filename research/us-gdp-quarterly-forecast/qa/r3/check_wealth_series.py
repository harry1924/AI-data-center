"""Independent reconstruction of quarter-aligned stock prices and wealth-chart inputs."""
from collections import defaultdict
from csv import DictReader
import json
from math import fsum, isclose
from pathlib import Path
import subprocess
import sys


def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(DictReader(f))


def close(a,b,key,tol=5e-8):
    assert isclose(float(a),float(b),rel_tol=1e-11,abs_tol=tol),(key,a,b)


def qtr(date):
    return f'{date[:4]}Q{1+(int(date[5:7])-1)//3}'


root=Path(sys.argv[1])
data=root/'data'
wealth=root.parent/'ai-wealth-effect'/'data'
new=read(data/'ai_wealth_history_charts.csv')
base={r['quarter']:r for r in read(data/'ai_wealth_paths.csv') if r['scenario']=='base'}
bridge={r['quarter']:r for r in read(data/'quarterly_ai_bridge.csv') if r['scenario']=='base'}
previous={r['quarter']:r for r in read(wealth/'quarterly.csv')}
projection={r['quarter']:float(r['price_ai_return']) for r in read(data/'ai_wealth_market_scenarios.csv')
            if r['scenario']=='base'}
cutoff={r['asset']:r for r in read(data/'raw/ai_wealth/market_cutoff_20261204.csv')}
prices={qtr(r['date']):float(r['GSPC']) for r in read(wealth/'raw/market_monthly_close.csv') if r['GSPC']}
weights=defaultdict(list)
for r in read(wealth/'ai_attribution_firm_quarter.csv'):
    weights[qtr(r['date'])].append(r)
params=json.loads((data/'wealth_calibration.json').read_text())['center']
exposures={qtr(r['date']):r for r in read(wealth/'equity_inputs.csv')}
raw_dates={qtr(r['date']):r for r in read(wealth/'raw/market_actual_close_dates.csv')}
raw_quotes={qtr(r['date']):r for r in read(wealth/'raw/market_monthly_close.csv')}
fred={r['observation_date']:r['SP500'] for r in read(wealth/'raw/SP500.csv')}
weight_audit={(r['quarter'],r['ticker']):r for r in read(data/'ai_wealth_history_basket_weights.csv')}
assert len(weight_audit)==160

nominal_permanent=0.; nominal_transient=0.
real_state={}
lag=[]
for q,b in base.items():
    if q<'2022Q1':
        continue
    attribution=params['bottom_weight']*float(b['gain_ai_bottom_bn'])+(1-params['bottom_weight'])*float(b['gain_ai_top_bn'])
    if q<='2026Q4':
        nominal_permanent+=params['permanence']*attribution
        nominal_transient=params['decay']*nominal_transient+(1-params['permanence'])*attribution
    else:
        nominal_permanent+=attribution
    effective=(nominal_permanent+nominal_transient)/float(b['pce_price'])
    lag.append(effective)
    pce=params['mpc']*fsum(w*x for w,x in zip(params['weights'],reversed(lag)))
    real_state[q]=(effective,pce)
assert len(new)==32 and [r['quarter'] for r in new]==[f'{y}Q{k}' for y in range(2022,2030) for k in range(1,5)]
portfolio=100.
max_fred_close_diff=0.
for row in new:
    q=row['quarter']
    if q in projection:
        rate=projection[q]
        assert row['market_status']=='forecast_assumption'
        assert row['wealth_status']=='forecast_estimate'
        assert row['sp500_price_index']=='',(q,'missing projected index')
    else:
        selected=weights[q]
        assert row['market_status']==('partial_quarter_price' if q=='2026Q4' else 'historical_price')
        assert row['wealth_status']==('nowcast_estimate' if q=='2026Q4' else 'historical_model_estimate')
        prevq=(f'{int(q[:4])-1}Q4' if q[-1]=='1' else f'{q[:5]}{int(q[-1])-1}')
        official=raw_dates[q]['GSPC_observed']
        if q=='2026Q4':
            official='2026-12-04'
            official_index=float(cutoff['GSPC']['2026-12-04'])
        else:
            official_index=float(fred[official])
        assert row['market_close_date']==official
        close(row['sp500_close_price'],official_index,(q,'Dated S&P source'))
        close(row['sp500_price_index'],100*official_index/float(fred[raw_dates['2022Q1']['GSPC_observed']]),(q,'Exact FRED index'))

        assert {r['ticker'] for r in selected}==set('AMD AMZN AVGO GOOG META MSFT NVDA ORCL'.split())
        def price_return(r):
            a=float(r['price_return'])
            if q=='2026Q4':
                day=cutoff[r['ticker']]
                a=(1+a)*float(day['2026-12-04'])/float(day['2026-12-03'])-1
            return a
        total_weight=fsum(float(r['market_weight']) for r in selected)
        holding_terms=[]
        for r in selected:
            ticker=r['ticker']
            out=weight_audit[q,ticker]
            assert out['shares_filed']==r['shares_filed'] < r['date']
            assert out['accession']==r['accession']
            a=float(raw_quotes[prevq][ticker])
            b=float(cutoff[ticker]['2026-12-04'] if q=='2026Q4' else raw_quotes[q][ticker])
            expected_date='2026-12-04' if q=='2026Q4' else raw_dates[q][f'{ticker}_observed']
            assert out['closing_price_date']==expected_date
            w=float(r['market_weight'])/total_weight
            opening=float(exposures[q]['us_eligible_opening_bn'])*float(r['market_weight'])
            for field,want in [('opening_price',a),('closing_price',b),
                               ('basket_weight',w),('covered_price_return',b/a-1),
                               ('basket_return_contribution',w*(b/a-1)),
                               ('resident_opening_holdings_nominal_bn',opening),
                               ('resident_closing_holdings_nominal_bn',opening*b/a)]:
                close(out[field],want,(q,ticker,field))
            holding_terms.append(opening*b/a)
        close(row['ai_basket_holdings_nominal_bn'],fsum(holding_terms),(q,'holdings (separate from wealth gains)'))
        rate=fsum(float(r['market_weight'])*price_return(r) for r in selected)/total_weight
        source_value=float(cutoff['GSPC']['2026-12-04']) if q=='2026Q4' else prices[q]
        actual_index=100*source_value/prices['2022Q1']
        diff=abs(float(row['sp500_price_index'])-actual_index)
        max_fred_close_diff=max(max_fred_close_diff,diff)
        close(row['sp500_price_index'],actual_index,(q,'price index independent Yahoo check'),.003)
    close(row['ai_basket_price_return_pct'],100*rate,(q,'basket price return'))
    if q!='2022Q1':
        portfolio*=1+rate
    close(row['ai_basket_price_index'],portfolio,(q,'independent chain linked basket'))
    for j,col,src in [(0,'wealth_ai_effective_real_bn','wealth_ai_stock_real_bn'),
                      (1,'wealth_ai_pce_real_saar_bn','wealth_ai_saar_bn')]:
        close(row[col],base[q][src],(q,col,'GDP study source'))
        close(row[col],real_state[q][j],(q,col,'independent recurrence'))
    if q in previous and q<='2026Q3':
        close(row['wealth_ai_effective_real_bn'],previous[q]['stock_ai_real_bn'],(q,'wealth study source'))
        close(row['wealth_ai_pce_real_saar_bn'],previous[q]['pce_ai_saar_bn'],(q,'wealth study source'))
    close(row['wealth_ai_gdp_growth_pp'],bridge[q]['ai_wealth_pp'],(q,'model GDP attribution'))
    assert row['status']==bridge[q]['status']
print('160 issuer/quarter weight, SEC dates and accession, raw price, marked holding and contribution records passed.')
print('32 periods of new charts; independent equity-chain, 32 effective stock/PCE and 32 GDP contribution values matched.')
print('FRED index vs historical equity input GSPC cross-check maximum index points:',max_fred_close_diff)
for row in (new[0],new[18],new[19],new[20],new[-1]):
    print(row['quarter'],*[row[k] for k in
          ('sp500_price_index','ai_basket_price_index','wealth_ai_effective_real_bn',
           'wealth_ai_pce_real_saar_bn','wealth_ai_gdp_growth_pp')])
relative=root.resolve().relative_to(Path(subprocess.check_output(
    ['git','-C',root,'rev-parse','--show-toplevel'],text=True).strip()))
repo=root.resolve().parents[len(relative.parts)-1]
prefix=f'{relative}/data'
prior='bd2d792b758a40e78fece89612d39078346095b5'
tracked=subprocess.check_output(['git','-C',repo,'ls-tree','-r','--name-only',prior,'--',prefix],text=True).splitlines()
existing=[x for x in tracked if x.endswith('.csv')]
for filename in existing:
    old=subprocess.check_output(['git','-C',repo,'show',f'{prior}:{filename}'])
    assert (repo/filename).read_bytes()==old,filename
print(len(existing),'existing CSVs bitwise unchanged against reviewed R2 commit.')
