"""Recompute U.S. GDP aggregate result fields from independently collected levels."""
from collections import defaultdict
from pathlib import Path
from math import isclose, fsum
from statistics import mean
import csv
import sys

root=Path(sys.argv[1])
def read(name):
    with (root/'data'/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))
def ordinal(s):
    s=s.replace('-','')
    assert len(s)==6 and s[4]=='Q' and s[-1] in '1234',s
    return int(s[:4])*4+int(s[-1])-1
def val(r,k):
    return float(r[k])
def near(actual,want,tol=1e-8,label=None):
    assert isclose(float(actual),float(want),rel_tol=1e-11,abs_tol=tol), (label,actual,want)
required=('pce_pp','fixed_pp','inventory_pp','government_pp','net_exports_pp','chain_residual_pp')
obs=read('quarterly.csv'); ann=read('annual.csv')
levels=defaultdict(dict)
for x in obs:
    q,s,status=x['quarter'],x['scenario'],x['status']
    index=ordinal(q)
    assert index not in levels[s],(q,s)
    levels[s][index]=val(x,'gdp_level_bn')
expected=set(range(ordinal('2026Q4'),ordinal('2029Q4')+1))
anchor=levels['base']
published=read('raw/nipa_through_2026q3.csv')
published={ordinal(r['quarter']):val(r,'gdp_level_bn') for r in published}
for i,y in anchor.items():
    if i in published:
        near(y,published[i],label=(i,'NIPA source history'))
for scen,L in levels.items():
    assert expected.issubset(L),(scen, 'missing forecast quarters')
    for i in sorted(L):
        if i<ordinal('2026Q4') and scen!='base':
            near(L[i],anchor[i],label=(scen,i,'identical unshocked history'))
counts=defaultdict(int)
for x in obs:
    q,s,status=x['quarter'],x['scenario'],x['status']
    L={**published,**{t:y for t,y in anchor.items() if t<ordinal('2026Q4')},**levels[s]}
    index=ordinal(q)
    total=val(x,'gdp_qoq_saar_pct')
    counts['rows']+=1
    lens=(q,s,status)
    assert x['status']==('actual' if index<ordinal('2026Q4') else 'nowcast' if index==ordinal('2026Q4') else 'forecast'),lens
    if index-1 in L:
        near(total,100*((L[index]/L[index-1])**4-1),.051 if status=='actual' else 2e-7,(lens,'SAAR'))
        counts['saar']+=1
    if index-4 in L and x['gdp_yoy_pct'] not in ('','NA'):
        near(val(x,'gdp_yoy_pct'),100*(L[index]/L[index-4]-1),.051 if status=='actual' else 2e-7,(lens,'YoY'))
        counts['yoy']+=1
    if all(x[k] not in ('','NA') for k in required):
        near(fsum(val(x,k) for k in required),total,2e-7,(lens,'expenditure'))
        counts['exp']+=1
    if all(x[k] not in ('','NA') for k in ('ai_direct_pp','ai_wealth_pp','non_ai_pp')):
        near(fsum(val(x,k) for k in ('ai_direct_pp','ai_wealth_pp','non_ai_pp')),total,2e-7,(lens,'AI'))
        counts['ai']+=1
    lo,hi=x['hist_error_band_lower_pct'],x['hist_error_band_upper_pct']
    if lo and hi:
        assert float(lo)<=float(hi),(lens,lo,total,hi)
        counts['bands']+=1
for x in ann:
    year,s=int(x['year']),x['scenario']
    L={**published,**{t:y for t,y in anchor.items() if t<ordinal('2026Q4')},**levels[s]}
    this=list(range(year*4,year*4+4))
    last=[i-4 for i in this]
    if all(q in L for q in this):
        cur=mean(L[i] for i in this)
        near(val(x,'gdp_level_bn'),cur,label=(year,s,'annual level'))
        if all(q in L for q in last):
            prior=mean(L[i] for i in last)
            near(val(x,'gdp_calendar_pct'),100*(cur/prior-1),2e-7,(year,s,'calendar'))
            near(val(x,'gdp_q4q4_pct'),100*(L[this[-1]]/L[last[-1]]-1),2e-7,(year,s,'Q4/Q4'))
            counts['annual']+=1
            if x['growth_carry_pct'] not in ('','NA'):
                prev_carry=100*(L[last[-1]]/prior-1)
                forward_carry=100*(L[this[-1]]/cur-1)
                a=val(x,'growth_carry_pct')
                if isclose(a,prev_carry,abs_tol=2e-7): counts['carry_entering']+=1
                elif isclose(a,forward_carry,abs_tol=2e-7): counts['carry_forward']+=1
                else: raise AssertionError((year,s,'carry',a,prev_carry,forward_carry))
print('Quarter status, level ratios, expenditure/AI contribution closures and annual aggregation passed',dict(counts))
exp=read('expenditure.csv')
groups=defaultdict(dict)
for row in exp:
    key=(row['scenario'],ordinal(row['quarter']))
    assert row['component'] not in groups[key]
    groups[key][row['component']]=row
comp={'goods','services','residential','equipment','structures','ipp','inventory','government','exports','imports'}
for (scen,t),components in groups.items():
    assert set(components)==comp
    quarter=next(iter(components.values()))['quarter']
    nom=sum((-1 if kind=='imports' else 1)*val(rec,'nominal_bn') for kind,rec in components.items())
    pub=val(next(iter(components.values())),'nominal_gdp_bn')
    is_actual=next(iter(components.values()))['status']=='actual'
    near(nom,pub,.0031 if is_actual else 2e-7,(scen,quarter,'signed nominal'))
    if is_actual:
        continue
    last=groups.get((scen,t-1),groups[(('base'),t-1)] if ('base',t-1) in groups else {})
    last_gdp=levels[scen].get(t-1,published.get(t-1))
    this_gdp=levels[scen][t]
    last_nom=val(next(iter(last.values())),'nominal_gdp_bn')
    x={}
    for key,row in components.items():
        prev=last[key]
        price=number=prev['price_ratio']
        if price in ('',None,'NA'):
            assert key=='inventory'
            price=last_nom/last_gdp
        prev_r=val(prev,'real_bn'); real=val(row,'real_bn')
        x[key]=(-1 if key=='imports' else 1)*float(price)*(real-prev_r)
    delta=sum(x.values())/last_nom
    near(this_gdp,last_gdp*(1+delta),label=(scen,quarter,'quarter chain prior price'))
    mult=100*sum((1+delta)**j for j in range(4))/last_nom
    for key,d in x.items():
        near(mult*d,components[key]['contribution_pp'],2e-7,(scen,quarter,key,'contributions'))
        counts['long_contrib']+=1
        if key=='inventory':
            assert components[key]['growth_saar_pct'] in ('','NA')
print('Nominal identities, chain forward and long-form contribution checks passed',len(groups),'component-quarter groups;',counts['long_contrib'],'forecast component contributions')
detail=read('ai_decomposition.csv')
for row in detail:
    if row['status']=='actual':
        continue
    near(val(row,'ai_investment_gross_pp')+val(row,'ai_import_pp'),row['ai_direct_pp'],2e-7,(row['quarter'],'AI imports once'))
    near(val(row,'wealth_all_gross_pp')+val(row,'wealth_import_pp'),row['wealth_all_pp'],2e-7,(row['quarter'],'wealth imports once'))
print('AI detail gross minus import closures passed',sum(row['status']!='actual' for row in detail),'forecast component-quarters')
# Remove incremental AI wealth from consumption and imports in component levels,
# then reaggregate an independent same-price counterfactual from the shared anchor.
import json
p=json.loads((root/'data/parameters.json').read_text())
wcal=json.loads((root/'data/wealth_calibration.json').read_text())
ai={(r['scenario'],ordinal(r['quarter'])):r for r in read('ai_wealth_paths.csv')}
pub_g=levels['base'][ordinal('2026Q4')]
for s in ('base','up','down'):
    near(levels[s][ordinal('2026Q4')],pub_g,label=(s,'common 2026Q4'))
    anchor_t=ordinal('2026Q3')
    baseline=groups['base',anchor_t]
    prevq={k:val(v,'real_bn') for k,v in baseline.items()}
    prev_n=val(baseline['goods'],'nominal_gdp_bn')
    prevp={k:v['price_ratio'] and float(v['price_ratio']) or prev_n/published[anchor_t] for k,v in baseline.items()}
    wealth_anchor=val(ai['base',anchor_t],'wealth_ai_saar_bn')
    bydetail={(x['scenario'],ordinal(x['quarter'])):x for x in detail}
    for t in sorted(expected):
        projection=groups[s,t]
        current={k:val(v,'real_bn') for k,v in projection.items()}
        wealth_gap=val(ai[s,t],'wealth_ai_saar_bn')-wealth_anchor
        gf, imf=p['wealth_goods_fraction'],1-wcal['center']['domestic']
        for k, f in [('goods',gf),('services',1-gf),('imports',imf)]:
            current[k]-=f*wealth_gap
        signed=lambda k: (-1 if k=='imports' else 1)
        delta=sum(signed(k)*(current[k]-prevq[k])*prevp[k] for k in comp)
        gt=100*((1+delta/prev_n)**4-1)
        g_pub=next(val(x,'gdp_qoq_saar_pct') for x in obs if x['scenario']==s and ordinal(x['quarter'])==t)
        near(g_pub-gt,bydetail[s,t]['ai_wealth_exact_pp'],2e-7,(s,t,'same-price strict no-AI-wealth'))
        prevq=current
        prevp={k:val(v,'price_ratio') for k,v in projection.items()}
        prev_n=sum(signed(k)*current[k]*prevp[k] for k in comp)
print('All 39 same-price no-AI-wealth counterfactuals separately recomputed, holding other components fixed')
# The central joint sensitivity must exactly reproduce the headline nowcast.
cases=read('nowcast_gdp_sensitivity.csv')
selection=read('nowcast_center.csv')[0]
capital={(val(r,'persistence'),val(r,'capital_delivery_share')):r for r in
         read('nowcast_capital_delivery_sensitivity.csv')}
for r in cases:
    key=(val(r,'import_export_persistence'),val(r,'capital_delivery_share'))
    near(val(r,'capital_goods_import_delta_saar_bn'),
         val(capital[key],'capital_goods_import_volume_delta_saar_mil')/1000)
central=next(r for r in cases if val(r,'import_export_persistence')==val(selection,'persistence') and
             val(r,'capital_delivery_share')==val(selection,'capital_delivery_share') and r['pce_case']=='estimated')
nowcast0=next(r for r in obs if r['quarter']=='2026Q4' and r['scenario']=='base')
near(central['gdp_qoq_saar_pct'],nowcast0['gdp_qoq_saar_pct'])
near(central['net_exports_pp'],nowcast0['net_exports_pp'])
assert len(cases)==len(capital)*len({r["pce_case"] for r in cases})
for band in read('annual_intervals.csv'):
    low, middle, hi=(val(band,k) for k in ('hist_error_band_lower_pct','central_pct','hist_error_band_upper_pct'))
    assert low<hi
    near(low,min(middle,val(band,'raw_p10_pct')))
    near(hi,max(middle,val(band,'raw_p90_pct')))
    near(middle,next(val(row,'gdp_calendar_pct') for row in ann
                     if row['scenario']=='base' and row['year']==band['year']))
print(f'{len(cases)} matched trade/capital delivery/PCE cases validated; selected Q4 and historical error band match')
