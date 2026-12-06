"""Independent Q4 anchor, component bridge and linked trade/delivery checks."""
from collections import defaultdict
from csv import DictReader
import json
from statistics import mean
from openpyxl import load_workbook
from math import exp, fsum, isclose, log
from pathlib import Path
import sys


def records(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(DictReader(f))


def check(a,b,label,atol=2e-7):
    assert isclose(float(a),float(b),rel_tol=1e-10,abs_tol=atol),(label,a,b)


def factor(rate):
    return (1+float(rate)/100)**.25


project=Path(sys.argv[1])
d=project/'data'
components=('goods','services','residential','equipment','structures','ipp',
            'inventory','government','exports','imports')
expenditure={(r['quarter'],r['scenario'],r['component']):r for r in records(d/'expenditure.csv')}
quarterly={(r['quarter'],r['scenario']):r for r in records(d/'quarterly.csv')}
q3=quarterly['2026Q3','base']
q4=quarterly['2026Q4','base']
annual={(r['year'],r['scenario']):r for r in records(d/'annual.csv')}
source=next(r for r in records(d/'raw/nipa_through_2026q3.csv') if r['quarter']=='2026Q3')
nominal=float(source['gdp_nominal_bn'])
last_level=float(source['gdp_level_bn'])
previous={k:float(source[k+'_real_bn']) for k in components}
price={k:float(source[k+'_nominal_bn'])/previous[k] if k!='inventory' else nominal/last_level
       for k in components}
current={k:float(expenditure['2026Q4','base',k]['real_bn']) for k in components}
weights={'goods':'pce_pp','services':'pce_pp','residential':'fixed_pp','equipment':'fixed_pp',
         'structures':'fixed_pp','ipp':'fixed_pp','inventory':'inventory_pp','government':'government_pp',
         'exports':'net_exports_pp','imports':'net_exports_pp'}


def aggregate(levels):
    terms={k:price[k]*(levels[k]-previous[k])*(-1 if k=='imports' else 1) for k in components}
    step=1+fsum(terms.values())/nominal
    annual_growth=100*(step**4-1)
    denominator=fsum(step**k for k in range(4))*100/nominal
    contributions={k:v*denominator for k,v in terms.items()}
    return step*last_level,annual_growth,contributions


gdp,rate,parts=aggregate(current)
check(gdp,q4['gdp_level_bn'],'Q4 anchor exact chain level')
check(rate,q4['gdp_qoq_saar_pct'],'Q4 anchor exact SAAR')
g=defaultdict(float)
for k,v in parts.items():
    check(v,expenditure['2026Q4','base',k]['contribution_pp'],(k,'Q4 component chain'))
    g[weights[k]]+=v
for key,pp in g.items():
    check(pp,q4[key],(key,'grouped quarterly'))
details={r['component']:r for r in records(d/'nowcast.csv')}
for k in components:
    if k!='inventory':
        actual=100*((current[k]/previous[k])**4-1)
        check(actual,details[k]['growth_saar_pct'],(k,'Q4 source assumption'))
print('Q4 observed GDP chain anchor and each published component:',rate,dict(g))

for s in ('up','down'):
    check(quarterly['2026Q4',s]['gdp_level_bn'],gdp,(s,'shared anchor'))
for table in ('ai_shock_quarterly.csv','ai_stress_quarterly.csv'):
    qs=records(d/table)
    anchor=[r for r in qs if r['quarter']=='2026Q4']
    assert anchor,table
    for row in anchor:
        check(row['gdp_qoq_saar_pct'],rate,(table,'shared Q4 origin'))
        check(row['gdp_level_bn'],gdp,(table,'shared Q4 level'))
    print(table,len(anchor),'shared anchor rows')
# Scenario calendar-year levels use historical B observations through 2026Q3
# and published quarter levels thereafter, never an average of rates.
for (year,scenario),r in annual.items():
    if year<'2026':
        continue
    idx=int(year)
    def average(y):
        quarterly_keys=[(f'{y}Q{i}',scenario) for i in range(1,5)]
        return fsum(float(quarterly.get(k,quarterly[k[0],'base'])['gdp_level_bn']) for k in quarterly_keys)/4
    check(average(idx),r['gdp_level_bn'],(year,scenario,'calendar level'))
    check(100*(average(idx)/average(idx-1)-1),r['gdp_calendar_pct'],(year,scenario,'calendar growth'))

trans={r['component']:r for r in records(d/'q4_growth_bridge.csv')}
for r in trans.values():
    check(r['new_start_pct'],q3['gdp_qoq_saar_pct'],'new Q3 start')
    check(r['new_end_pct'],rate,'new Q4 end')
    check(r['old_end_pct'],1.423073191093227,'retained old issue-history anchor')
for field,expected in [('new_contribution_change_pp',rate-float(q3['gdp_qoq_saar_pct'])),
                       ('old_contribution_change_pp',1.423073191093227-float(q3['gdp_qoq_saar_pct']))]:
    check(fsum(float(r[field]) for r in trans.values()),expected,('Q3→Q4 waterfall',field))
known_q3={**{k:float(q3[k]) for k in g},'chain_residual_pp':float(q3['chain_residual_pp'])}
bridge_labels={'consumption':'pce_pp','fixed investment':'fixed_pp','inventory':'inventory_pp',
               'government':'government_pp','net exports':'net_exports_pp','chain residual':'chain_residual_pp'}
for row in trans.values():
    key=bridge_labels.get(row['component'],row['component'])
    if key in known_q3:
        check(row['new_contribution_change_pp'],float(q4[key])-known_q3[key],(key,'Q3→Q4 published change'))
print(len(trans),'Q3→Q4 waterfall components close for current and previous anchor.')

new_grid=records(d/'nowcast_gdp_sensitivity.csv')
print(len(new_grid),'trade/delivery combinations published.')

# Reapply PCE assumptions and (persistence, delivery)-matched quantities.
trade={(r['component'],float(r['persistence'])):float(r['growth_saar_pct'])
       for r in records(d/'nowcast_trade_sensitivity.csv')}
cap={(float(r['persistence']),float(r['capital_delivery_share'])):r
     for r in records(d/'nowcast_capital_absorption.csv')}
normal_months={}
book10=load_workbook(d/'nowcast_raw'/'ft900_exhibit10.xlsx',data_only=True,read_only=True)
year=0
side=''
for row in book10.active.values:
    key=str(row[0]).split(' ')[0]
    if key.isdigit() and len(key)==4:
        year=int(key)
    if row[1] in ('Imports','Exports'):
        side=row[1]
    if year==2026 and side=='Imports' and isinstance(row[4],(float,int)):
        normal_months[key]=row[4]
book10.close()
q2_cap=mean(normal_months[x] for x in ('April','May','June'))
q3_cap=mean(normal_months[x] for x in ('July','August','September'))
q4_expected=q3_cap*exp(.5*max(-.06,min(.06,log(q3_cap/q2_cap))))
assert len(cap)==25
for key, row in cap.items():
    p, share=key
    q4_import=float(row['q4_projected_capital_import_monthly_mil'])
    total=12*(q4_import-q3_cap)
    normal=12*(q4_expected-q3_cap)
    excess=total-normal
    booked=excess*share
    check(row['q4_expected_capital_import_monthly_mil'],q4_expected,(key,'normal from April-September only'))
    assert row['normal_method']=='carry50'
    for field,value in [('import_volume_delta',total),('normal_import_delta',normal),
                        ('surprise_import_delta',excess),('fixed_equipment_assumed',booked),
                        ('surprise_unresolved',excess-booked)]:
        check(row[f'capital_goods_{field}_saar_mil'],value,(key,field))
    assert row['capital_goods_identified_inventory_delta_saar_mil']=='' and row['capital_goods_identified_other_use_saar_mil']==''
print('Physical capital goods ledger closes across 25 scenarios. Normal q4 benchmark independently from FT900:',q4_expected)

pce={'estimated':{}}
for r in records(d/'nowcast_pce_flat_test.csv'):
    for case in ('flat_october','weak','strong'):
        pce.setdefault(case,{})[r['component']]=float(r[case])
inventory={r['inventory_case']:float(r['inventory_contribution_pp'])
           for r in records(d/'nowcast_inventory_sensitivity.csv')}
cases={i:(values,inventory['central']) for i,values in pce.items()}
cases.update({f'{a}_pce_{a}_inventory':(pce[a],inventory[a]) for a in ('weak','strong')})
domestic_equipment=float(records(d/'nowcast_capital_delivery.csv')[0]['equipment_proxy_pre_delivery_saar_pct'])
case_ids=set()
maximum=-float('inf')
minimum=float('inf')
for row in new_grid:
    p=float(row['import_export_persistence'])
    delivery=float(row['capital_delivery_share'])
    case=row['pce_case']
    assert (p,delivery,case) not in case_ids
    case_ids.add((p,delivery,case))
    c=cap[p,delivery]
    increment=float(c['capital_goods_import_volume_delta_saar_mil'])/1000
    levels={k:previous[k]*factor(details[k]['growth_saar_pct']) for k in components if k!='inventory'}
    pce_path,inventory_pp=cases[case]
    levels['inventory']=previous['inventory']+inventory_pp*nominal/(400*price['inventory'])
    for k in ('exports','imports'):
        levels[k]=previous[k]*factor(trade[k,p])
    for k,v in pce_path.items():
        levels[k]=previous[k]*factor(v)
    levels['equipment']=previous['equipment']*factor(domestic_equipment)+float(c['capital_goods_fixed_equipment_assumed_saar_mil'])/1000
    check(levels['equipment'],previous['equipment']*factor(c['equipment_growth_saar_pct']),(p,delivery,'domestic equipment and matched increment'))
    _,gr,pp=aggregate(levels)
    for field,v in [('gdp_qoq_saar_pct',gr),('net_exports_pp',pp['exports']+pp['imports']),
                    ('equipment_pp',pp['equipment']),('pce_pp',pp['goods']+pp['services']),
                    ('inventory_pp',pp['inventory']),('capital_goods_import_delta_saar_bn',increment)]:
        check(row[field],v,(p,delivery,case,field))
    maximum=max(maximum,gr)
    minimum=min(minimum,gr)
assert len(case_ids)==len(cap)*len(cases)
print('R4 joint sensitivity from physical equipment volumes and quarter chain:',len(case_ids),minimum,maximum)
parameters=json.loads((d/'parameters.json').read_text())
transition=parameters['q1_overlap_weights']
handoff={(r['case'],r['quarter'],r['component']):r
         for r in records(d/'q4_q1_handoff_comparison.csv')}
for r in records(d/'nowcast_trade_overlap.csv'):
    k=r['component']
    if k=='inventory':
        continue
    q4_level=float(r['q4_real_saar_mil'])
    q1_level=float(r['q1_real_saar_mil'])
    q4_cf=float(r['q4_counterfactual_real_saar_mil'])
    q1_cf=float(r['q1_counterfactual_real_saar_mil'])
    check(q4_level/1000,current[k],(k,'overlap series must start at exactly the published Q4 level'))
    check(100*((q1_level/q4_level)**4-1),r['q1_direct_qoq_saar_pct'],(k,'direct Q1 overlap rate'))
    old_engine=float(handoff['new_anchor_old_handoff','2027Q1',k]['real_saar_bn'])
    blended=(1-transition.get(k,0))*old_engine+transition.get(k,0)*q1_level/1000
    check(blended,expenditure['2027Q1','base',k]['real_bn'],(k,'actual model blending'))
    check(100*((q1_cf/q4_cf)**4-1),r['q1_counterfactual_qoq_saar_pct'],(k,'Q1 no pulse rate'))
    assert abs(float(r['q1_level_shock_pct'])) < abs(float(r['q4_level_shock_pct'])), k
print('Monthly trade and delivery carryover levels reproduce Q1 direct rates and smaller pulse.')

w=load_workbook(d/'nowcast_raw'/'r4'/'gdpnow.xlsx',read_only=True,data_only=True)
for row in records(d/'r4_external_nowcast_bridge.csv'):
    tab,ref=row['workbook_range'].split('!')
    cells=w[tab][ref][0]
    fields=('GDP_saar_pct','PCE_pp','equipment_pp','IP_pp','nonres_structures_pp','residential_pp',
            'government_pp','net_exports_pp','inventory_pp')
    for field,c in zip(fields,cells[2:]):
        check(row[field],c.value,(row['vintage_date_et'],field))
ny=[r for r in records(d/'nowcast_raw'/'r4'/'nyfed_2026Q4.csv') if r['Update']=='4-Dec' and r['Nowcast']]
assert len(ny)>5 and all(float(r['Nowcast'])==2.974 for r in ny)
jobs=next(r for r in ny if r['Data Series']=='All Employees: Total nonfarm')
check(jobs['Impact'],-.048,'New York Fed employment release impact')
print('Atlanta exact model workbook releases and NY Dec 4 2.974/service rows verified.')

# Check selected PCE path and inventory deflator against independent aggregation
# of the contemporaneous forecast residual tables, and verify actual October.
pce_errors=records(d/'nowcast_pce_backtest.csv')
history_outside=lambda r: not ('2020Q1'<=r['quarter']<='2021Q2')
source_json=json.loads((d/'nowcast_raw'/'nipa_2_8_6_monthly.json').read_text())
result=json.loads(json.loads(source_json['Steps'][-1]['Prompts'][0]['PromtData'])['Table'])
matrix=[[c['CV'] for c in row] for row in result['Data_Rows']]
byspec={r['component']:r for r in records(d/'nowcast_pce_flat_test.csv')}
months=records(d/'nowcast_monthly_path.csv')
for k,line in [('goods','2'),('services','13')]:
    cases_keys={a['method'] for a in pce_errors if a['component']==k}
    scores={a:mean(abs(float(r['actual_minus_forecast_pp'])) for r in pce_errors
                   if r['component']==k and r['method']==a and history_outside(r)) for a in cases_keys}
    assert min(scores,key=scores.__getitem__)==byspec[k]['selected_method']
    source_line=next(r for r in matrix if r[0]==line)
    values={sub:float(source_line[i].replace(',','')) for i,(year,sub) in enumerate(zip(matrix[0],matrix[1]))
            if year=='2026' and sub in ('JUL','AUG','SEP','OCT')}
    path=[r for r in months if r['component']==k and r['series']=='bea_real_pce']
    assert len(path)==3
    check(path[0]['value'],values['OCT'],(k,'official October PCE'))
    assert path[0]['status']=='observed' and all(r['status']=='model' for r in path[1:])
    growth=100*((mean(float(r['value']) for r in path)/mean(values[m] for m in ('JUL','AUG','SEP')))**4-1)
    check(byspec[k]['baseline'],growth,(k,'monthly levels to quarterly SAAR'))
    print(k,'PCE model MAE by specification',scores)
inv_errors=records(d/'nowcast_inventory_backtest.csv')
scores={df:mean(abs(float(r['actual_minus_forecast_pp'])) for r in inv_errors
                if r['deflator']==df and history_outside(r)) for df in {r['deflator'] for r in inv_errors}}
inv_rows=records(d/'nowcast_inventory_details.csv')
preferred=next(r for r in inv_rows if r.get('selected','').lower()=='true')
assert min(scores,key=scores.__getitem__)==preferred['deflator']
print('Inventory deflator MAE ranking',scores)

from math import sqrt
trade_rows=records(d/'nowcast_trade_replay.csv')
for r in records(d/'nowcast_trade_replay_summary.csv'):
    subset=[x for x in trade_rows if x['component']==r['component'] and x['persistence']==r['persistence']
            and (r['period_set']=='1996-2025' or x['october']>='2010-10')]
    assert len(subset)==int(r['n'])
    for metric,origin in [('q4_rmse_pp','q4_error_pp'),('q1_rmse_pp','q1_error_pp'),
                          ('six_month_rmse_log_pct','six_month_rmse_log_pct')]:
        check(r[metric],sqrt(mean(float(x[origin])**2 for x in subset)),(r['component'],r['period_set'],metric))
score_rows=records(d/'nowcast_q1_handoff_scores.csv')
q1_rows=records(d/'nowcast_q1_handoff_replay.csv')
for r in score_rows:
    w=float(r['handoff_weight'])
    train=r['split'].startswith('training')
    subset=[x for x in q1_rows if x['component']==r['component'] and (x['origin_october']<'2019-10')==train]
    err=[(1-w)*float(x['trend_saar_pct'])+w*float(x['continuation_saar_pct'])-float(x['actual_saar_pct'])
         for x in subset]
    assert len(subset)==int(r['n'])
    check(r['mae_pp'],mean(map(abs,err)),(r,'handoff MAE'))
    check(r['rmse_pp'],sqrt(mean(z*z for z in err)),(r,'handoff RMSE'))
for k,v in transition.items():
    alternatives=[r for r in score_rows if r['component']==k and r['split'].startswith('training')
                  and float(r['handoff_weight'])<=.5]
    selected=min(alternatives,key=lambda r:float(r['mae_pp']))
    check(v,selected['handoff_weight'],(k,'handoff training-optimal weight'))
print(len(trade_rows),'six-month trade episodes aggregated;',len(score_rows),'Q1 splice weights checked.')
