"""Quarterly expenditure forecast. Real flow data are 2017 USD bn SAAR."""
from pathlib import Path
import csv
import json
from statistics import mean
from build_ai_wealth_paths import WCAL, historical_wealth_support
from housing_wealth import HousingState, housing_history
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data'
P=json.loads((DATA/'parameters.json').read_text())
COMP=('goods','services','residential','equipment','structures','ipp','inventory','government','exports','imports')
FLOW=tuple(k for k in COMP if k!='inventory')
FIXED=('residential','equipment','structures','ipp')
AI=('equipment','structures','ipp')
SCENARIOS=('base','up','down')
STOCK_IMPORT_SHARE=1-WCAL['center']['domestic']
HOUSING_FIELDS={'goods':'housing_goods_saar_bn','services':'housing_services_saar_bn','imports':'housing_import_saar_bn'}

def read(name):
    with (DATA/name).open(encoding='utf-8-sig') as stream:
        return list(csv.DictReader(stream))

def write(name,rows):
    rows=list(rows)
    with (DATA/name).open('w',newline='',encoding='utf-8') as stream:
        w=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)

def number(row,key):
    return float(row[key]) if row.get(key) not in ('',None) else None

def date_step(q,i):
    x=4*int(q[:4])+int(q[-1])-1+i
    return f'{x//4}Q{x%4+1}'

def rate(now,previous,power=4):
    return 100*((now/previous)**power-1)

def factor(saar):
    return (1+saar/100)**.25

def gdp_data():
    history=[]
    for r in read('raw/nipa_through_2026q3.csv'):
        if r['quarter']<P['start_training']: continue
        needed=('disposable_income_real_bn','gdp_level_bn',*(f'{k}_real_bn' for k in COMP))
        assert all(number(r,k) is not None for k in needed),r['quarter']
        history.append({k:(v if k=='quarter' else number(r,k)) for k,v in r.items()})
    return history

def aipaths():
    return {(r['quarter'],r['scenario']):{**{k:number(r,k) for k in
            (*[f'ai_{x}_bn' for x in AI],'ai_import_bn','wealth_ai_saar_bn','wealth_all_saar_bn',
             'ai_nominal_total_bn','ai_direct_pp','wealth_ai_pp')},'capex_status':r['capex_status']}
            for r in read('ai_wealth_paths.csv')}

def wealth_history():
    return historical_wealth_support()

def channel(k,a,stock_import_share=STOCK_IMPORT_SHARE):
    if k in AI: return a.get('ai_'+k+'_bn') or 0.
    w=a.get('wealth_all_saar_bn') or 0.
    housing=a.get(HOUSING_FIELDS.get(k,'')) or 0.
    if k=='goods': return P['wealth_goods_fraction']*w+housing
    if k=='services': return (1-P['wealth_goods_fraction'])*w+housing
    if k=='imports': return (a.get('ai_import_bn') or 0.)+stock_import_share*w+housing
    return 0.

def series(history,wealth,housing=None,stock_import_share=STOCK_IMPORT_SHARE):
    housing=housing or {}
    rates={k:[] for k in (*FLOW,'income','gdp')}
    for old,r in zip(history,history[1:]):
        for k in FLOW:
            before,after=old[f'{k}_real_bn'],r[f'{k}_real_bn']
            if k in HOUSING_FIELDS:
                before-=channel(k,{**housing.get(old['quarter'],{}),'wealth_all_saar_bn':wealth.get(old['quarter'],0.)},stock_import_share)
                after-=channel(k,{**housing.get(r['quarter'],{}),'wealth_all_saar_bn':wealth.get(r['quarter'],0.)},stock_import_share)
            rates[k].append(rate(after,before))
        rates['income'].append(rate(r['disposable_income_real_bn'],old['disposable_income_real_bn']))
        rates['gdp'].append(rate(r['gdp_level_bn'],old['gdp_level_bn']))
    return rates

def fitted(r,k,dates,holdout=False):
    x=[]; y=[]
    income=r['income']
    for i in range(2,len(r[k])):
        # Keep pandemic in evaluation. Winsorize extreme observations for estimation.
        # AI-sector trend is estimated through 2019 to avoid re-fitting boom growth.
        if not holdout and k in AI and dates[i]>='2020Q1':continue
        # Full models are fit on all usable dates. This uses only past observations.
        x.append([1,np.clip(r[k][i-1],-12,12)/5,np.clip(r[k][i-2],-12,12)/5,np.clip(income[i-1],-8,8)/5])
        y.append(np.clip(r[k][i],-15,15))
    X=np.array(x); Y=np.array(y)
    return np.linalg.solve(X.T@X+np.diag([0,P['ridge'],P['ridge'],P['ridge']]),X.T@Y)

def ar(b,last,last2,income):
    return float(b@np.array([1,np.clip(last,-12,12)/5,np.clip(last2,-12,12)/5,np.clip(income,-8,8)/5]))

def policies():
    for s in SCENARIOS:
        sign=P['scenario_scale'][s]
        for t in range(13):
            a={k:v[t] for k,v in P['baseline_policy'].items()}
            # Scenario shocks ramp in after the common Q4 information set.
            wave=min(t/2,1)*(.91**max(t-4,0))
            a['funds']+=sign*.45*wave
            a['real_10y']+=sign*.17*wave
            a['hy_spread']+=(-.4 if s=='up' else 1.6 if s=='down' else 0)*wave
            a['dollar_index']+=sign*.8*wave
            a['wti']+=sign*4*wave
            a['external_growth']+=sign*.9*wave
            a['housing_growth']+=sign*1.5*wave
            a['tariff_rate']+=(-.5 if s=='up' else 3 if s=='down' else 0)*wave
            a['fiscal_income']+=sign*.13*wave
            a['investment_incentive']+=sign*.22*wave
            yield dict(quarter=date_step('2026Q4',t),scenario=s,**a)

def forecast_rate(k,own,last2,last_income,b,a,prior,total_demand,employment,savings_gap,core_pce,output_gap,feedback_scale=1.):
    long_run=P['long_run_saar'][k]
    center=.38*ar(b,own,last2,last_income)+.62*long_run
    # Coefficients convert a 1-point macro deviation to a component SAAR point.
    # The rate gap uses ex ante short real policy and the long real yield.
    ff_gap=a['funds']-core_pce-.9
    credit=a['hy_spread']-3.0
    long_gap=a['real_10y']-1.75
    oil_change=100*(a['wti']/prior['wti']-1)
    dollar_change=100*(a['dollar_index']/prior['dollar_index']-1)
    tariff_change=a['tariff_rate']-prior['tariff_rate']
    income_gap=last_income-2
    a_fx=a['external_growth']-2.4
    adjustments={
        'goods': .36*income_gap+.30*(employment-.75)-.52*ff_gap-.16*credit
                 -.06*oil_change-.09*tariff_change+.21*savings_gap,
        'services': .28*income_gap+.23*(employment-.75)-.17*ff_gap-.04*oil_change+.12*savings_gap,
        'residential': -2.7*long_gap-.48*ff_gap-1.15*credit+.38*a['housing_growth'],
        'equipment': -1.4*long_gap-.73*credit+.46*(total_demand-2)+a['investment_incentive']-.22*tariff_change,
        'structures': -2.05*long_gap-1.10*credit+.29*(total_demand-2)+a['investment_incentive']*.55,
        'ipp': -.52*long_gap-.29*credit+.33*(total_demand-2)+a['investment_incentive']*.5,
        'government': a['fiscal_purchases'],
        'exports': 1.05*a_fx-.32*dollar_change-.10*tariff_change,
        'imports': 1.05*(total_demand-2)+.26*dollar_change-.36*tariff_change-.035*(a['tariff_rate']-10),
    }
    capacity_drag=feedback_scale*.38*max(output_gap-.3,0) if k in ('goods','services',*FIXED) else 0.
    return float(np.clip(center+adjustments[k]-capacity_drag,*P['bounds_saar'][k]))

def aggregate(previous,real,prices):
    """Prior-quarter prices Laspeyres step. Inventory investment is a flow."""
    denominator=previous['gdp_nominal_bn']
    dollars={k:(-1 if k=='imports' else 1)*previous[k+'_price']*(real[k]-previous[k+'_real_bn'])
             for k in COMP}
    dq=sum(dollars.values())/denominator
    qratio=1+dq
    nominal={k:prices[k]*real[k] for k in COMP}
    nominal_gdp=sum(v if k!='imports' else -v for k,v in nominal.items())
    saar_multiplier=100*(qratio**3+qratio**2+qratio+1)/denominator
    return (previous['gdp_level_bn']*qratio,nominal,nominal_gdp,
            {k:x*saar_multiplier for k,x in dollars.items()},saar_multiplier)

def build(history,paths,wealth,*,scenarios=SCENARIOS,policy_rows=None,forecast_only=False,
          housing_spec='central',housing_case='baseline',horizon=13,rolling=False,
          stock_import_share=STOCK_IMPORT_SHARE,feedback_scale=1.,save_inputs=True,apply_overlap=True,nowcast_override=None,overlap_weight_override=None):
    anchor=history[-1]['quarter']
    housing=housing_history(housing_spec)
    rates=series(history,wealth,housing,stock_import_share)
    train_dates=[r['quarter'] for r in history[1:]]
    coeff={k:fitted(rates,k,train_dates) for k in FLOW}
    if not forecast_only and save_inputs: write('estimated_coefficients.csv',[
        {'component':k,'intercept':b[0],'lag1_div5':b[1],'lag2_div5':b[2],'income_lag_div5':b[3],
         'last_training':'2019Q4' if k in AI else train_dates[-1]} for k,b in coeff.items()])
    raw_nowcast={r['component']:float(r['growth_saar_pct']) for r in read('nowcast.csv')}
    if nowcast_override is not None:
        raw_nowcast.update(nowcast_override)
    assert set(COMP)<=set(raw_nowcast),raw_nowcast.keys()
    overlap = {}
    if not rolling and anchor=='2026Q3' and apply_overlap and (DATA/'nowcast_trade_overlap.csv').exists():
        overlap = {r['component']:r for r in read('nowcast_trade_overlap.csv')}
        source = overlap_weight_override if overlap_weight_override is not None else P['q1_overlap_weights']
        overlap = {k:dict(r,handoff_weight=source[k]) for k,r in overlap.items() if k in source}
    assumptions=list(policies()) if policy_rows is None else policy_rows
    if not forecast_only and save_inputs: write('assumptions.csv',assumptions)
    amap={(a['scenario'],a['quarter']):a for a in assumptions}

    qq=[]; detailed=[]; channels=[]; diagnostic=[]; path_by={}
    hist_by={r['quarter']:r for r in history}
    realized={}
    for r in history:
        q=r['quarter']
        if q<'2008Q1': continue
        old=hist_by[date_step(q,-1)]
        g=rate(r['gdp_level_bn'],old['gdp_level_bn'])
        raw={k:r[k+'_pp'] for k in COMP}
        residual=g-sum(raw.values())
        nominal_residual=r['gdp_nominal_bn']-sum(r[k+'_nominal_bn']*(-1 if k=='imports' else 1) for k in COMP)
        assert abs(nominal_residual)<.015,(q,nominal_residual)
        realized[q]=r['gdp_level_bn']
        if forecast_only: continue
        pathdata=paths.get((q,'base'),{})
        previous_ai=paths.get((old['quarter'],'base'),{})
        gross=imp=ai=aw=wgross=wtotal=wimp=None
        if pathdata and previous_ai and q>='2022Q1':
            def price(k): return old[k+'_nominal_bn']/old[k+'_real_bn']
            def change(k): return pathdata[k]-previous_ai[k]
            ratio=r['gdp_level_bn']/old['gdp_level_bn']
            mult=100*(ratio**3+ratio**2+ratio+1)/old['gdp_nominal_bn']
            gross=mult*sum(price(k)*change('ai_'+k+'_bn') for k in AI)
            imp=-mult*price('imports')*change('ai_import_bn')
            wp=P['wealth_goods_fraction']*price('goods')+(1-P['wealth_goods_fraction'])*price('services')
            net=wp-price('imports')*stock_import_share
            wgross=mult*wp*change('wealth_ai_saar_bn')
            aw=mult*net*change('wealth_ai_saar_bn')
            wtotal=mult*net*change('wealth_all_saar_bn')
            wimp=-mult*price('imports')*stock_import_share*change('wealth_all_saar_bn')
            ai=gross+imp
        row=record(q,'base','actual',r['gdp_level_bn'],g,rate(r['gdp_level_bn'],hist_by[date_step(q,-4)]['gdp_level_bn'],1) if date_step(q,-4) in hist_by else None,
                   raw,residual,ai,aw)
        qq.append(row)
        for k in COMP:
            level,nominal=r[k+'_real_bn'],r[k+'_nominal_bn']
            old_level=old[k+'_real_bn']
            detailed.append(dict(quarter=q,scenario='base',status='actual',component=k,real_bn=level,nominal_bn=nominal,
                                 price_ratio=nominal/level if level and k!='inventory' else None,
                                 gdp_weight_pct=100*nominal/r['gdp_nominal_bn'],
                                 growth_saar_pct=rate(level,old_level) if k!='inventory' else None,
                                 contribution_pp=raw[k],nominal_gdp_bn=r['gdp_nominal_bn'],nominal_residual_bn=nominal_residual))
        if ai is not None:
            channels.append(dict(quarter=q,scenario='base',status='actual',ai_direct_pp=ai,ai_investment_gross_pp=None,
                                 ai_import_pp=None,ai_wealth_pp=aw,wealth_all_pp=None,wealth_ai_gross_pp=None,
                                 wealth_all_gross_pp=None,wealth_import_pp=None,non_ai_pp=row['non_ai_pp'],
                                 ai_wealth_exact_pp=None))
            channels[-1].update(ai_investment_gross_pp=gross,ai_import_pp=imp,wealth_all_pp=wtotal,
                                wealth_ai_gross_pp=wgross,wealth_import_pp=wimp)

    for scenario in scenarios:
        current=dict(history[-1])
        for k in COMP:
            if k=='inventory':
                current[k+'_price']=current['gdp_nominal_bn']/current['gdp_level_bn']
            else: current[k+'_price']=current[k+'_nominal_bn']/current[k+'_real_bn']
        state={k:rates[k][-2:].copy() for k in FLOW}
        income=mean(np.clip(rates['income'][-4:],-1,5))
        gap=P['initial_gap_pct']
        unemp=P['initial_unemployment_pct']
        core_pce=P['initial_core_pce_pct']
        savings=current['savings_nominal_bn']/current['disposable_income_nominal_bn']*100
        prev_gdp_growth=rates['gdp'][-1]
        employed_saar=.65
        calendar=realized.copy()
        previous_a=amap[scenario,date_step(anchor,1)]
        stock={**paths[(anchor,'base')],**housing.get(anchor,{})}
        house=HousingState.from_history(spec=housing_spec,through=anchor)
        counter=current.copy()
        anchor_ai_wealth=stock['wealth_ai_saar_bn']
        for t in range(horizon):
            q=date_step(anchor,t+1)
            bridge_active=not t and not rolling
            status='nowcast' if bridge_active else 'forecast'
            a=amap[scenario,q]
            h_growth=a['housing_growth']
            if not bridge_active and housing_case=='flat': h_growth=0.
            if not bridge_active and housing_case=='down': h_growth=-5.
            if not bridge_active and housing_case=='up': h_growth=5.
            a={**a,'housing_growth':h_growth}
            target={**paths[(q,scenario)],**house.step(q,h_growth,core_pce)}
            real={}; prices={}
            reference = paths.get((q,'base'),target)
            reference_prev = paths.get((date_step(q,-1),'base'),stock)
            for k in COMP:
                if k!='inventory':
                    tariff=(a['tariff_rate']-previous_a['tariff_rate'])
                    path_p=P['price_saar'][k]
                    if k in ('services','government'): path_p+=.51*(core_pce-2)
                    if k in ('goods','imports'): path_p+=.35*tariff+.035*100*(a['wti']/previous_a['wti']-1)
                    prices[k]=current[k+'_price']*factor(path_p)
                else:
                    prices[k]=current[k+'_price']*factor(P['price_saar'][k])
            for k in FLOW:
                last_level=current[k+'_real_bn']
                old_channel=channel(k,stock,stock_import_share)
                new_channel=channel(k,target,stock_import_share)
                if not bridge_active:
                    gr=forecast_rate(k,state[k][-1],state[k][-2],income,coeff[k],a,previous_a,
                                     prev_gdp_growth,employed_saar,5.-savings,core_pce,gap,feedback_scale)
                    real[k]=(last_level-old_channel)*factor(gr)+new_channel
                    if t==1 and k in overlap:
                        bridge = overlap[k]
                        # Overlap rates are gross (already include ordinary AI-linked
                        # activity). Retain a distinct increment only for scenario
                        # paths relative to the common base, including wealth imports.
                        baseline_old = channel(k,{**stock,**reference_prev},stock_import_share)
                        baseline_new = channel(k,{**target,**reference},stock_import_share)
                        delta_real = (baseline_old-old_channel)*factor(gr)+new_channel-baseline_new
                        near = last_level*factor(float(bridge['q1_growth_saar_pct']))+delta_real
                        weight = float(bridge['handoff_weight'])
                        assert 0<=weight<=1
                        real[k] += weight*(near-real[k])
                        gr=rate(real[k]-new_channel,last_level-old_channel)
                else:
                    # The expenditure nowcast already contains wealth and AI.
                    real[k]=last_level*factor(raw_nowcast[k])
                    gr=rate(real[k]-new_channel,last_level-old_channel)
                state[k].append(gr)
            if not bridge_active:
                inventory_target=P['inventory_target_share']*current['gdp_level_bn']
                trade_runup=2.5*(a['tariff_rate']-previous_a['tariff_rate'])
                real['inventory']=inventory_target+P['forecast_inventory_reversion']*(current['inventory_real_bn']-inventory_target)+trade_runup
                if t==1 and 'inventory' in overlap:
                    bridge=overlap['inventory']
                    weight=float(bridge['handoff_weight'])
                    early=float(bridge['q1_inventory_level_bn'])
                    real['inventory']+=weight*(early+trade_runup-real['inventory'])
            else:
                # Interpret the bridge's inventory input as a GDP contribution.
                real['inventory']=current['inventory_real_bn']+raw_nowcast['inventory']*current['gdp_nominal_bn']/(400*current['inventory_price'])
            level,nominal,nominal_gdp,pp,m=aggregate(current,real,prices)
            g=rate(level,current['gdp_level_bn'])
            calendar[q]=level
            gross_inv=m*sum(current[k+'_price']*((target.get('ai_'+k+'_bn') or 0)-(stock.get('ai_'+k+'_bn') or 0)) for k in AI)
            ai_import=-m*current['imports_price']*((target.get('ai_import_bn') or 0)-(stock.get('ai_import_bn') or 0))
            wprice=sum(current[k+'_price']*v for k,v in [('goods',P['wealth_goods_fraction']),('services',1-P['wealth_goods_fraction'])])
            net_wm=wprice-current['imports_price']*stock_import_share
            dw=(target['wealth_ai_saar_bn']-stock['wealth_ai_saar_bn'])
            dw_all=(target['wealth_all_saar_bn']-stock['wealth_all_saar_bn'])
            # Hold prices and non-wealth components fixed. The alternate
            # expenditure path removes only post-anchor AI wealth support.
            difference=target['wealth_ai_saar_bn']-anchor_ai_wealth
            alternate=dict(real)
            alternate['goods']-=P['wealth_goods_fraction']*difference
            alternate['services']-=(1-P['wealth_goods_fraction'])*difference
            alternate['imports']-=stock_import_share*difference
            alt_level,alt_nominal,alt_total,_,_=aggregate(counter,alternate,prices)
            exact=g-rate(alt_level,counter['gdp_level_bn'])
            counter.update(gdp_level_bn=alt_level,gdp_nominal_bn=alt_total)
            for k in COMP:
                counter[k+'_real_bn']=alternate[k]
                counter[k+'_nominal_bn']=alt_nominal[k]
                counter[k+'_price']=prices[k]
            ai=gross_inv+ai_import
            aw=m*net_wm*dw
            row=record(q,scenario,status,level,g,rate(level,calendar[date_step(q,-4)],1),pp,0.,ai,aw)
            qq.append(row)
            channels.append(dict(quarter=q,scenario=scenario,status=status,ai_direct_pp=ai,
                ai_investment_gross_pp=gross_inv,ai_import_pp=ai_import,ai_wealth_pp=aw,
                wealth_all_pp=m*net_wm*dw_all,wealth_ai_gross_pp=m*wprice*dw,wealth_all_gross_pp=m*wprice*dw_all,
                wealth_import_pp=-m*current['imports_price']*stock_import_share*dw_all,
                non_ai_pp=row['non_ai_pp'],ai_wealth_exact_pp=exact))
            for k in COMP:
                detailed.append(dict(quarter=q,scenario=scenario,status=status,component=k,real_bn=real[k],
                    nominal_bn=nominal[k],price_ratio=prices[k],gdp_weight_pct=100*nominal[k]/nominal_gdp,
                    growth_saar_pct=rate(real[k],current[k+'_real_bn']) if k!='inventory' else None,
                    contribution_pp=pp[k],nominal_gdp_bn=nominal_gdp,nominal_residual_bn=0.))
                for suffix,value in [('real_bn',real[k]),('nominal_bn',nominal[k]),('price',prices[k])]:
                    current[k+'_'+suffix]=value
            eps=.04*max(a['external_growth']-2.1,0)
            potential=P['potential_growth_pct']+eps
            gap+=.25*(g-potential)
            unemp=max(3.0,min(8.0,unemp-.11*(g-potential)))
            employed_saar=.68+.42*feedback_scale*(g-potential)
            income=2+.42*(employed_saar-.68)+a['fiscal_income']-.04*100*(a['wti']/previous_a['wti']-1)
            savings=.77*savings+.23*4.5 + .07*(a['hy_spread']-3)
            core_pce=2+.81*(core_pce-2)+.07*gap+.08*(a['tariff_rate']-previous_a['tariff_rate'])
            diagnostic.append(dict(quarter=q,scenario=scenario,potential_saar_pct=potential,output_gap_pct=gap,
                unemployment_pct=unemp,employment_growth_saar_pct=employed_saar,core_pce_yoy_proxy_pct=core_pce,
                labor_productivity_saar_proxy_pct=g-employed_saar,real_disposable_income_growth_saar_pct=income,
                savings_rate_pct=savings,
                housing_pce_saar_bn=target['housing_consumption_saar_bn'],
                housing_import_saar_bn=target['housing_import_saar_bn'],
                pdfp_contribution_pp=sum(pp[k] for k in ('goods','services',*FIXED))))
            current['gdp_level_bn']=level
            current['gdp_nominal_bn']=nominal_gdp
            stock=target; previous_a=a; prev_gdp_growth=g
        path_by[scenario]=calendar
    return qq,detailed,channels,diagnostic,path_by

def record(q,s,status,y,g,yy,pp,res,ai,wealth):
    return dict(quarter=q,scenario=s,status=status,gdp_level_bn=y,gdp_qoq_saar_pct=g,gdp_yoy_pct=yy,
                hist_error_band_lower_pct=None,hist_error_band_upper_pct=None,pce_pp=pp['goods']+pp['services'],
                fixed_pp=sum(pp[k] for k in FIXED),inventory_pp=pp['inventory'],government_pp=pp['government'],
                net_exports_pp=pp['exports']+pp['imports'],chain_residual_pp=res,ai_direct_pp=ai,
                ai_wealth_pp=wealth,non_ai_pp=g-ai-wealth if ai is not None and wealth is not None else None)

def annualize(path_by):
    for s,levels in path_by.items():
        for y in range(2009,2030):
            if s!='base' and y<2026: continue
            curr=[levels[f'{y}Q{i}'] for i in range(1,5)]
            prev=[levels[f'{y-1}Q{i}'] for i in range(1,5)]
            yield dict(year=y,scenario=s,status='actual' if y<=2025 else 'nowcast' if y==2026 else 'forecast',
                       gdp_level_bn=mean(curr),gdp_calendar_pct=rate(mean(curr),mean(prev),1),
                       gdp_q4q4_pct=rate(curr[-1],prev[-1],1),growth_carry_pct=rate(prev[-1],mean(prev),1))

def q4_choices(anchor):
    """Joint Q4 sensitivity. Match equipment delivery and trade at the same persistence."""
    inputs={r['component']:float(r['growth_saar_pct']) for r in read('nowcast.csv')}
    trade={(r['component'],float(r['persistence'])):float(r['growth_saar_pct'])
           for r in read('nowcast_trade_sensitivity.csv')}
    capital={(float(r['persistence']),float(r['capital_delivery_share'])):r
             for r in read('nowcast_capital_delivery_sensitivity.csv')}
    pce_rows=read('nowcast_pce_flat_test.csv')
    pce={'estimated':{}}
    for case in ('flat_october','weak','strong'):
        pce[case]={r['component']:float(r[case]) for r in pce_rows}
    inventory={r['inventory_case']:float(r['inventory_contribution_pp'])
               for r in read('nowcast_inventory_sensitivity.csv')}
    cases={case:(overrides,None) for case,overrides in pce.items()}
    cases.update({f'{case}_pce_{case}_inventory':(pce[case],inventory[case]) for case in ('weak','strong')})
    prices={k:anchor[k+'_nominal_bn']/anchor[k+'_real_bn'] if k!='inventory'
            else anchor['gdp_nominal_bn']/anchor['gdp_level_bn'] for k in COMP}
    base={**anchor,**{k+'_price':v for k,v in prices.items()}}
    results=[]
    for (persistence,delivery),cap in sorted(capital.items()):
        for case,(pce_override,inventory_override) in cases.items():
            rates_q4={**inputs,**pce_override}
            if inventory_override is not None:
                rates_q4['inventory']=inventory_override
            for k in ('exports','imports'):
                rates_q4[k]=trade[k,persistence]
            rates_q4['equipment']=float(cap['equipment_growth_saar_pct'])
            real={k:base[k+'_real_bn']*factor(rates_q4[k]) for k in FLOW}
            real['inventory']=base['inventory_real_bn']+rates_q4['inventory']*base['gdp_nominal_bn']/(400*prices['inventory'])
            level,_,_,pp,_=aggregate(base,real,prices)
            results.append(dict(import_export_persistence=persistence,capital_delivery_share=delivery,
                pce_case=case,gdp_qoq_saar_pct=rate(level,base['gdp_level_bn']),
                net_exports_pp=pp['exports']+pp['imports'],equipment_pp=pp['equipment'],
                capital_goods_import_delta_saar_bn=float(cap['capital_goods_import_volume_delta_saar_mil'])/1000,
                pce_pp=pp['goods']+pp['services'],inventory_pp=pp['inventory']))
    write('nowcast_gdp_sensitivity.csv',results)

if __name__=='__main__':
    # Import the caller-independent module object once so perturbations use one configuration.
    from integration import run
    run()
