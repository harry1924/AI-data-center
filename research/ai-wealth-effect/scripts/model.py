"""Wealth flows and GDP counterfactuals, frozen 2026-12-04 vintage."""
from pathlib import Path
from statistics import mean
from collections import defaultdict
from dataclasses import dataclass
from math import isclose
import csv
import json
import tempfile

from reproduce_prior import reproduce

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data'
P=json.loads((DATA/'parameters.json').read_text())
Q3='2026-07-01'
Q4='2026-10-01'
LEGACY={'mpc':.014270095230409171,'domestic':.84,'permanence':1,'decay':0,'weights':[.1,.2,.3,.4]}

def rows(path):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

def out(name,data):
    with (DATA/name).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(data[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(data)

def read_series(path, name, divisor=1):
    return {r['observation_date']:float(r[name])/divisor for r in rows(path)
            if r[name] not in ('','.','NA')}

def quarter(date):
    return f'{date[:4]}Q{(int(date[5:7])-1)//3+1}'

def as_number(row,key):
    value=row.get(key)
    return float(value) if value not in (None,'','.','NA') else None

def project(dates, gain, price, s):
    weights=s['weights']
    assert isclose(sum(weights),1,abs_tol=1e-12) and all(w>=0 for w in weights)
    assert 0<=s['permanence']<=1 and 0<=s['decay']<1 and 0<=s['domestic']<=1
    permanent=temporary=0
    real=[]; model=[]
    for t,d in enumerate(dates):
        new=gain[d]
        permanent+=s['permanence']*new
        temporary=s['decay']*temporary+(1-s['permanence'])*new
        real.append((permanent+temporary)/price[d])
        c=s['mpc']*sum(w*real[t-l] for l,w in enumerate(weights) if l<=t)
        a=c*s['domestic']
        model.append({'date':d,'permanent_nominal_bn':permanent,'temporary_nominal_bn':temporary,
            'stock_real_bn':real[-1],'pce_saar_bn':c,'domestic_saar_bn':a})
    return {r['date']:r for r in model}

def effect(dates,gain,price,gdp,s):
    a=project(dates,gain,price,s)
    for i,d in enumerate(dates):
        r=a[d]
        D=r['domestic_saar_bn']
        r['level_pct']=100*D/gdp[d]
        if i:
            previous=dates[i-1]; lag=a[previous]['domestic_saar_bn']; q=gdp[d]/gdp[previous]-1
            r['qoq_pp']=(D-lag)*100/gdp[previous]*(4+6*q+4*q*q+q*q*q)
            r['qoq_exact_pp']=100*((gdp[d]/gdp[previous])**4-((gdp[d]-D)/(gdp[previous]-lag))**4)
        if i>=4:
            last=dates[i-4]; prev=a[last]['domestic_saar_bn']
            r['yoy_pp']=100*(D-prev)/gdp[last]
            r['yoy_exact_pp']=100*(gdp[d]/gdp[last]-(gdp[d]-D)/(gdp[last]-prev))
        if i>=7:
            recent, earlier = dates[i-3:i+1], dates[i-7:i-3]
            y, y0 = sum(gdp[k] for k in recent), sum(gdp[k] for k in earlier)
            c, c0 = (sum(a[k]['domestic_saar_bn'] for k in span) for span in (recent,earlier))
            r['rolling4_pp'] = 100*(c-c0)/y0
            r['rolling4_exact_pp'] = 100*(y/y0-(y-c)/(y0-c0))
    return a

def annual(dates,gdp,a):
    by_year=defaultdict(list)
    for d in dates:
        by_year[int(d[:4])].append(d)
    out={}
    for y,ds in by_year.items():
        if len(ds)!=4 or len(by_year.get(y-1,[]))!=4:
            continue
        prev=by_year[y-1]
        Y,Y0=mean(gdp[d] for d in ds),mean(gdp[d] for d in prev)
        D=mean(a[d]['domestic_saar_bn'] for d in ds)
        D0=mean(a[d]['domestic_saar_bn'] for d in prev)
        out[y]={'gdp_saar_bn':Y,'gdp_growth_pct':100*(Y/Y0-1),
             'pce_saar_bn':mean(a[d]['pce_saar_bn'] for d in ds),'domestic_saar_bn':D,
             'level_pct':100*D/Y,'growth_pp':100*(D-D0)/Y0,
             'growth_exact_pp':100*(Y/Y0-(Y-D)/(Y0-D0))}
    return out

def build(prior, legacy_actual):
    hist=prior/'raw_wealth'
    broad=read_series(hist/'equity_revaluation_fred.csv','BOGZ1FR153064475Q',1000)
    real_gdp=read_series(hist/'GDPC1.csv','GDPC1')
    price=read_series(hist/'DPCERD3Q086SBEA.csv','DPCERD3Q086SBEA',100)
    dates=sorted(d for d in real_gdp if P['all_listed_initialization']<=d<=Q3)+[Q4]
    old_gdp={**real_gdp,Q4:real_gdp[Q3]}
    old_price={**price,Q4:price[Q3]}
    pce_month=read_series(DATA/'macro/PCEPI_recent.csv','PCEPI',100)
    price[Q4]=pce_month['2026-10-01']
    gdp={**real_gdp,Q4:real_gdp[Q3]*(1+P['q4_gdpnow_saar']/100)**.25}
    observed={r['date']:r for r in rows(DATA/'equity_inputs.csv')}
    def series(key,d,fallback):
        if d in observed:
            v=as_number(observed[d],key)
            if v is not None: return v
        return fallback
    all_gain={d:series('gain_all_bn',d,broad.get(d,0)) for d in dates}
    listed={d:series('gain_eligible_bn',d,broad.get(d,0)*P['listed_resident_share_history']) for d in dates}
    bottom={d:series('gain_ai_bottom_bn',d,0) for d in dates}
    top={d:series('gain_ai_top_bn',d,0) for d in dates}
    for d in dates:
        assert d in observed and as_number(observed[d],'gain_eligible_bn') is not None,d
    for d in (Q3,Q4):
        assert d in observed and all(as_number(observed[d],k) is not None for k in
                    ('gain_all_bn','gain_eligible_bn','gain_ai_bottom_bn','gain_ai_top_bn')), d
    specs={}
    for k in ('low','center','high'):
        spec=P[k]; w=spec['bottom_weight']
        g={d:w*bottom[d]+(1-w)*top[d] if d>=P['ai_measurement_start'] else 0 for d in dates}
        specs[k]=(g,effect(dates,g,price,gdp,spec))
    g,center=specs['center']
    attribution={}
    for name,source in [('bottom',bottom),('top',top)]:
        attribution[name]=effect(dates,{d:source[d] if d>=P['ai_measurement_start'] else 0 for d in dates},
                                 price,gdp,P['center'])
    all_stock=effect(dates,listed,price,gdp,P['center'])
    all_specs=[effect(dates,listed,price,gdp,P[k]) for k in ('low','center','high')]
    broad_legacy=effect(dates,all_gain,price,gdp,P['center'])
    zero_ai={d:(0 if d>=Q3 else g[d]) for d in dates}
    zero_now=effect(dates,zero_ai,price,gdp,P['center'])
    direct_source=json.loads((prior/'work/quarterly_decomposition_data.json').read_text())
    direct={a['quarter']:a for a in direct_source['quarterly_rows']}
    legacy_gain={d:.5*broad.get(d,0) if '2023-01-01'<=d<Q3 else 0 for d in dates}
    legacy=effect(dates,legacy_gain,old_price,old_gdp,LEGACY)
    close(legacy[Q3]['qoq_pp'],legacy_actual['q3_2026_growth_contribution_saar_pp'])
    close(annual(dates,old_gdp,legacy)[2026]['growth_pp'],legacy_actual['annual_2026_growth_contribution_accounting_pp'])

    def status(d):
        return 'BEA已公布／股权即时估计' if d==Q3 else ('股权部分季度／GDPNow' if d==Q4 else 'Z.1已公布／AI归因估算')
    records=[]; plotted=[]
    for i,d in enumerate(dates):
        a=center[d]; alls=all_stock[d]; old=legacy[d]
        records.append(dict(date=d,quarter=quarter(d),status=status(d),gdp_saar_bn=gdp[d],
            pce_price=price[d],gain_ai_bn=g[d],gain_resident_listed_bn=listed[d],
            gain_all_bn=all_gain[d],gain_ai_bottom_bn=bottom[d],gain_ai_top_bn=top[d]))
        if d<'2022-01-01': continue
        q=quarter(d)
        exact=100*((gdp[d]/gdp[dates[i-1]])**4-1)
        published=direct[q]['gdp_growth_saar_pct'] if q in direct else exact
        ai_direct=direct[q]['ai_direct_pp'] if q in direct else ''
        nonai=published-ai_direct-a['qoq_pp'] if ai_direct!='' else ''
        if ai_direct!='': close(published,ai_direct+nonai+a['qoq_pp'])
        values=[x[1][d]['qoq_pp'] for x in specs.values()]
        plotted.append({**records[-1],'gain_eligible_bn':listed[d],'gdp_growth_saar_pct':published,
            'gdp_growth_saar_exact_pct':exact,'stock_ai_real_bn':a['stock_real_bn'],
            'stock_all_real_bn':alls['stock_real_bn'],'pce_ai_saar_bn':a['pce_saar_bn'],
            'pce_ai_actual_q_bn':a['pce_saar_bn']/4,'pce_all_saar_bn':alls['pce_saar_bn'],
            'domestic_ai_saar_bn':a['domestic_saar_bn'],'domestic_ai_actual_q_bn':a['domestic_saar_bn']/4,
            'domestic_all_saar_bn':alls['domestic_saar_bn'],'gdp_level_ai_pct':a['level_pct'],
            'gdp_level_all_pct':alls['level_pct'],'gdp_qoq_ai_pp':a['qoq_pp'],'gdp_yoy_ai_pp':a['yoy_pp'],
            'gdp_yoy_ai_exact_pp':a['yoy_exact_pp'],'gdp_qoq_ai_exact_pp':a['qoq_exact_pp'],
            'gdp_qoq_all_pp':alls['qoq_pp'],'gdp_qoq_all_exact_pp':alls['qoq_exact_pp'],
            'gdp_yoy_all_pp':alls['yoy_pp'],'gdp_yoy_all_exact_pp':alls['yoy_exact_pp'],
            'rolling4_ai_pp':a['rolling4_pp'],'rolling4_ai_exact_pp':a['rolling4_exact_pp'],
            'rolling4_all_pp':alls['rolling4_pp'],'rolling4_all_exact_pp':alls['rolling4_exact_pp'],
            'gdp_qoq_ai_bottom_only_pp':attribution['bottom'][d]['qoq_pp'],
            'gdp_qoq_ai_top_only_pp':attribution['top'][d]['qoq_pp'],
            'gdp_qoq_ai_low_pp':min(values),'gdp_qoq_ai_high_pp':max(values),
            'gdp_qoq_ai_low_spec_pp':specs['low'][1][d]['qoq_pp'],
            'gdp_qoq_ai_high_spec_pp':specs['high'][1][d]['qoq_pp'],
            'gdp_qoq_ai_zero_market_pp':zero_now[d]['qoq_pp'],'gdp_qoq_broad_unadjusted_pp':broad_legacy[d]['qoq_pp'],
            'ai_direct_pp':ai_direct,'non_ai_residual_pp':nonai,'prior_ai_qoq_pp':old['qoq_pp']})
        range_all=[path[d]['qoq_pp'] for path in all_specs]
        plotted[-1].update(gdp_qoq_all_low_pp=min(range_all),gdp_qoq_all_high_pp=max(range_all))
    out('model_inputs.csv',records)
    out('quarterly.csv',plotted)
    A=annual(dates,gdp,center); all_a=annual(dates,gdp,all_stock)
    alternatives={name:annual(dates,gdp,arr) for name,(_,arr) in specs.items()}
    attribution_year={name:annual(dates,gdp,a) for name,a in attribution.items()}
    all_annual=[annual(dates,gdp,a) for a in all_specs]
    broad_annual=annual(dates,gdp,broad_legacy)
    yearly=[]
    for y,r in A.items():
        if y<2022:continue
        values=[arr[y]['growth_pp'] for arr in alternatives.values()]
        f=all_a[y]
        yearly.append(dict(year=y,status='Q4条件即时估计' if y==2026 else 'GDP已公布／模型估算',
            gdp_growth_pct=r['gdp_growth_pct'],pce_ai_saar_bn=r['pce_saar_bn'],
            domestic_ai_saar_bn=r['domestic_saar_bn'],gdp_level_ai_pct=r['level_pct'],
            growth_ai_pp=r['growth_pp'],growth_ai_exact_pp=r['growth_exact_pp'],
            growth_all_pp=f['growth_pp'],growth_all_exact_pp=f['growth_exact_pp'],
            pce_all_saar_bn=f['pce_saar_bn'],domestic_all_saar_bn=f['domestic_saar_bn'],
            gdp_level_all_pct=f['level_pct'],growth_ai_low_pp=min(values),growth_ai_high_pp=max(values),
            growth_ai_low_spec_pp=alternatives['low'][y]['growth_pp'],
            growth_ai_high_spec_pp=alternatives['high'][y]['growth_pp'],
            growth_ai_zero_market_pp=annual(dates,gdp,zero_now)[y]['growth_pp'],
            growth_ai_bottom_only_pp=attribution_year['bottom'][y]['growth_pp'],
            growth_ai_top_only_pp=attribution_year['top'][y]['growth_pp']))
        all_band=[a[y]['growth_pp'] for a in all_annual]
        yearly[-1].update(growth_all_low_pp=min(all_band),growth_all_high_pp=max(all_band),
                          growth_broad_unadjusted_pp=broad_annual[y]['growth_pp'])
        close(r['growth_pp'],center[f'{y}-10-01']['rolling4_pp'])
        close(r['growth_exact_pp'],center[f'{y}-10-01']['rolling4_exact_pp'])
    out('annual.csv',yearly)

    bridge=[]
    def step(label,flows,prices,growth,s):
        m=effect(dates,flows,prices,growth,s)
        y=annual(dates,growth,m)[2026]
        row=dict(step=label,q3_pp=m[Q3]['qoq_pp'],annual_pp=y['growth_pp'],q3_level_pct=m[Q3]['level_pct'])
        for field in ('q3_pp','annual_pp','q3_level_pct'):
            row['delta_'+field]=row[field]-bridge[-1][field] if bridge else 0
        bridge.append(row)
    step('旧结果复现',legacy_gain,old_price,old_gdp,LEGACY)
    step('Q4宏观更新',legacy_gain,price,gdp,LEGACY)
    update={d:(.5*all_gain[d] if d>='2023-01-01' else 0) for d in dates}
    step('加入Q3与Q4重估即时估计',update,price,gdp,LEGACY)
    restrict={d:(.5*listed[d] if d>='2023-01-01' else 0) for d in dates}
    step('穿透上市居民持股',restrict,price,gdp,LEGACY)
    attrib={d:(g[d] if d>='2023-01-01' else 0) for d in dates}
    step('使用两条AI归因路径',attrib,price,gdp,LEGACY)
    step('纳入2022年正负重估',g,price,gdp,LEGACY)
    s={**LEGACY,'permanence':P['center']['permanence'],'decay':P['center']['decay']}
    step('区分永久和暂时重估',g,price,gdp,s)
    s={**s,'mpc':P['center']['mpc']}
    step('重新校准股票MPC',g,price,gdp,s)
    s={**s,'weights':P['center']['weights']}
    step('换用六季度消费响应',g,price,gdp,s)
    step('换用国内增加值比例',g,price,gdp,P['center'])
    last=bridge[-1]
    strict=dict(step='严格反事实增长差',q3_pp=center[Q3]['qoq_exact_pp'],
                annual_pp=A[2026]['growth_exact_pp'],q3_level_pct=center[Q3]['level_pct'])
    strict.update({f'delta_{k}':strict[k]-last[k] for k in ('q3_pp','annual_pp','q3_level_pct')})
    bridge.append(strict)
    out('bridge.csv',bridge)
    counter={d:(.05*listed[d] if '2020-01-01'<=d<'2022-01-01' else g[d]) for d in dates}
    init=[]
    for label,flows in [('2022起可辨路径',g),('2023初置零',attrib),('2020-2021按5%预置',counter)]:
        m=effect(dates,flows,price,gdp,P['center'])
        an=annual(dates,gdp,m)[2026]
        init.append(dict(case=label,level_2022q1_pct=m['2022-01-01']['level_pct'],
                         q3_level_pct=m[Q3]['level_pct'],q3_pp=m[Q3]['qoq_pp'],annual_pp=an['growth_pp']))
    out('initial_conditions.csv',init)
    return yearly,plotted

def close(a,b):
    assert isclose(a,b,rel_tol=0,abs_tol=1e-9),(a,b)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)
        legacy=reproduce(path)
        annual_rows,quarterly_rows=build(path,legacy)
    print('2026Q3',next(r for r in quarterly_rows if r['date']==Q3))
    print('2026 calendar year',annual_rows[-1])
