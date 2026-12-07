"""Independently reaggregate stress-table GDP levels and challenge scenario constraints."""
from collections import defaultdict
from math import fsum
from pathlib import Path
from statistics import mean
import sys
from check_transmission import rows, verify, index

d=Path(sys.argv[1])
quads=rows(d/'ai_stress_quarterly.csv')
annual=rows(d/'ai_stress_annual.csv')
inputs=rows(d/'ai_stress_inputs.csv')
baseline=index(d/'quarterly_ai_bridge.csv','quarter')
anchors={q:float(r['gdp_level_bn']) for (q,s),r in baseline.items() if s=='base'}
historical_investment=mean(float(r['ai_real_bn']) for (q,s),r in baseline.items()
                           if s=='base' and q.startswith('2026'))
gkey='gdp_qoq_saar_pct'
lkey='gdp_level_bn'


def number(row, field):
    return float(row[field])


def groups(records, date):
    store=defaultdict(dict)
    for r in records:
        key=(r['investment_case'],float(r['stock_drop_pct']))
        assert r[date] not in store[key],(key,r[date])
        store[key][r[date]]=r
    return dict(store)


def assets_at(row):
    return fsum(number(row,field) for field in ('ai_equipment_bn','ai_structures_bn','ai_ipp_bn'))


q=groups(quads,'quarter')
a=groups(annual,'year')
inp=groups(inputs,'quarter')
assert set(q)==set(a)==set(inp) and len(q)==24
target_buckets={}
for (invest,drop),series in a.items():
    goal=number(series['2027'],'ai_investment_growth_2027_pct')
    target_buckets.setdefault(round(goal,8),set()).add(drop)
assert len(target_buckets)==6
assert all(drops=={0.,10.,20.,30.} for drops in target_buckets.values())
assert {50.,25.,0.,-20.} <= set(target_buckets)
ordered=sorted(target_buckets,reverse=True)
verify(ordered[0]-ordered[1],10.,'ten percentage point additional slowdown')
baseline_key=max((key for key in q if key[1]==0.0),
                  key=lambda g:number(a[g]['2027'],'ai_investment_growth_2027_pct'))
bq,ba,bi=q[baseline_key],a[baseline_key],inp[baseline_key]
q_seq=['2026Q4']+[f'{year}Q{k}' for year in range(2027,2030) for k in range(1,5)]
max_accum_close=0
common_investment_loss={}
for key,qr in q.items():
    invest,drop=key
    ir=inp[key]
    assert sorted(qr)==q_seq==sorted(ir),(key,sorted(qr),sorted(ir))
    verify(qr['2026Q4'][lkey],anchors['2026Q4'],(key,'shared Q4 GDP level'))
    prior=anchors['2026Q3']
    acc=0.
    for j,t in enumerate(q_seq):
        row=qr[t]
        level=number(row,lkey)
        grow=100*((level/prior)**4-1)
        verify(row[gkey],grow,(key,t,'calculated growth'))
        b_level=number(bq[t],lkey)
        diff=level-b_level
        acc+=diff/4
        for col,want in [('gdp_level_diff_bn',diff),('gdp_level_diff_pct',100*diff/b_level),
                         ('gdp_growth_diff_pp',grow-number(bq[t],gkey)),
                         ('cumulative_real_output_diff_bn',acc)]:
            verify(row[col],want,(key,t,col))
        prior=level
        asset_fields=('ai_equipment_bn','ai_structures_bn','ai_ipp_bn')
        asset=assets_at(ir[t])
        assert all(number(ir[t],x)>=0. for x in asset_fields),(key,t,'negative delivery')
        if 'ai_real_bn' in ir[t]:
            verify(ir[t]['ai_real_bn'],asset,(key,t,'asset total'))
        pct=asset/assets_at(bi[t])
        if j>=4:
            verify(pct,assets_at(ir['2027Q4'])/assets_at(bi['2027Q4']),(key,t,'retained constant wedge'))
        else:
            full=assets_at(ir['2027Q4'])/assets_at(bi['2027Q4'])
            verify(pct,1-(1-full)*j/4,(key,t,'ramped departure'))
        for x in (*asset_fields,'ai_import_bn','ai_nominal_total_bn'):
            if x in ir[t]:
                verify(ir[t][x],number(bi[t],x)*pct,(key,t,x))
        if (invest,0.) in inp:
            for x in (*asset_fields,'ai_import_bn','ai_nominal_total_bn'):
                if x in ir[t]:
                    verify(ir[t][x],inp[invest,0.][t][x],(key,t,x,'equity-independent asset path'))
        opt=('wealth_ai_saar_bn','wealth_all_saar_bn')
        if all(x in ir[t] for x in opt):
            ref20=inp[baseline_key[0],20.][t]
            for x in opt:
                want=number(bi[t],x)+(number(ref20,x)-number(bi[t],x))*drop/20
                verify(ir[t][x],want,(key,t,x,'scaled mark consumption'))
    own_ai=mean(assets_at(ir[f'2027Q{i}']) for i in range(1,5))
    def gdp_year(y):
        return mean(float(qr[t][lkey]) if t in qr else anchors[t] for t in (f'{y}Q{i}' for i in range(1,5)))
    accum=0
    for y,row in sorted(a[key].items()):
        year=int(y)
        level=gdp_year(year)
        growth=100*(level/gdp_year(year-1)-1)
        diff=level-number(ba[y],lkey)
        accum+=diff
        for k,v in [('ai_real_2027_bn',own_ai),('ai_investment_growth_2027_pct',100*(own_ai/historical_investment-1)),
                    ('gdp_calendar_pct',growth),(lkey,level),('gdp_level_diff_bn',diff),
                    ('gdp_level_diff_pct',100*diff/number(ba[y],lkey)),
                    ('gdp_growth_diff_pp',growth-number(ba[y],'gdp_calendar_pct')),
                    ('cumulative_real_output_diff_bn',accum)]:
            verify(row[k],v,(key,y,k))
    max_accum_close=max(max_accum_close,abs(accum-acc))
    verify(accum,acc,(key,'Quarterly vs annual cumulative flow'))
print('Stress scenarios',len(q),'quarter rows',len(quads),'annual rows',len(annual),
      'maximum quarterly/annual cumulative flow difference',max_accum_close)
for k, ar in a.items():
    r=ar['2027']
    print(k,'AI growth',r['ai_investment_growth_2027_pct'],'GDP 2027/28/29',
          '/'.join(f'{number(ar[str(y)],"gdp_calendar_pct"):.6f}' for y in range(2027,2030)))
