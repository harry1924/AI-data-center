"""Independent reconstruction of the center investment and wealth transmission in USD bn."""
import csv
import json
from math import fsum, isclose
from pathlib import Path
from statistics import mean
import sys


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as file:
        return list(csv.DictReader(file))


def index(source, period, scenario='scenario'):
    return {(r[period],r[scenario]):r for r in rows(source)}


def verify(a, b, context, tol=1e-8):
    assert isclose(float(a),float(b),abs_tol=tol,rel_tol=1e-11), (context,a,b)


def val(row, *keys):
    return tuple(float(row[k]) for k in keys)


def baseline_transmission(project):
    data=project/'data'
    equity=index(data/'ai_wealth_market_scenarios.csv','quarter')
    wealth=index(data/'ai_wealth_paths.csv','quarter')
    invest=index(data/'ai_shock_inputs.csv','quarter')
    bridge=index(data/'quarterly_ai_bridge.csv','quarter')
    macro=index(data/'ai_shock_annual.csv','year')
    settings=json.loads((data/'wealth_calibration.json').read_text())['center']
    shortlist={r['ticker'] for r in rows(project.parent/'ai-wealth-effect/data/ai_attribution_firm_quarter.csv')}
    assert shortlist==set('AMD AMZN AVGO GOOG META MSFT NVDA ORCL'.split())
    print('US resident AI stock basket:', ', '.join(sorted(shortlist)))
    quarter='2027Q1'
    b,w=equity[quarter,'base'],equity[quarter,'W']
    opening,close,ratio=val(b,'open_ai_basket_bn','end_ai_basket_bn','price_ai_return')
    verify(close,opening*(1+ratio),'baseline end basket')
    verify(val(w,'end_ai_basket_bn')[0],close*.8,'W close once')
    nominal_gap=close*.2
    real_gap=nominal_gap/float(wealth[quarter,'base']['pce_price'])
    full=real_gap*settings['mpc']
    print(f'Opening {opening:.9f}, baseline close {close:.9f}, nominal gap {nominal_gap:.9f}, real gap {real_gap:.9f}, annual full consumption {full:.9f}')
    d=[]
    consumption={}
    for quarter in sorted(q for q,s in equity if s=='W'):
        pbase,pstress=equity[quarter,'base'],equity[quarter,'W']
        a,z=wealth[quarter,'base'],wealth[quarter,'W']
        d.append((float(pbase['end_ai_basket_bn'])-float(pstress['end_ai_basket_bn']))/float(a['pce_price']))
        consumption[quarter]=settings['mpc']*fsum(k*x for k,x in zip(settings['weights'],reversed(d)))
        for tag in ('ai','all'):
            field=f'wealth_{tag}_saar_bn'
            verify(consumption[quarter],float(a[field])-float(z[field]),(quarter,tag))
    for year in ('2027','2028','2029'):
        realized=mean(v for q,v in consumption.items() if q.startswith(year))
        net=realized*settings['domestic']
        gap=-float(macro[year,'W']['gdp_level_diff_bn'])
        rate=-float(macro[year,'W']['gdp_growth_diff_pp'])
        print(year,'W gross and net actual PCE loss, GDP average level loss and growth loss:', realized,net,gap,rate)
    prior=mean(float(x['ai_real_bn']) for (q,s),x in bridge.items() if s=='base' and q.startswith('2026'))
    sums={}
    for k in ('B','I'):
        subset=[v for (q,s),v in invest.items() if s==k and q.startswith('2027')]
        sums[k]=[mean(float(r[c]) for r in subset) for c in ('ai_real_bn','ai_import_bn')]
    growth={k:100*(v[0]/prior-1) for k,v in sums.items()}
    verify(growth['B']-growth['I'],10,'2027 annual growth target')
    lost=sums['B'][0]-sums['I'][0]
    freed=sums['B'][1]-sums['I'][1]
    gdp=-float(macro['2027','I']['gdp_level_diff_bn'])
    print('I growth B/I, real investment B/I, % level loss, import reduction, domestic net volume loss, GDP level loss:',growth['B'],growth['I'],sums['B'][0],sums['I'][0],100*lost/sums['B'][0],freed,lost-freed,gdp)
    for (q,s),r in bridge.items():
        verify(float(r['ai_investment_gross_pp'])+float(r['ai_import_pp']),r['ai_direct_pp'],(q,s,'AI gross less imports'))
    print('Gross + import offset equals net in all',len(bridge),'quarter/scenario records.')
    basket=rows(data/'ai_wealth_basket_coverage.csv')
    assert {x['ticker'] for x in basket}==shortlist and len(basket)==8
    verify(fsum(float(x['cutoff_household_exposure_nominal_bn']) for x in basket),opening,'resident basket sum')
    for row in rows(data/'ai_wealth_mechanism_quarterly.csv'):
        q=row['quarter']
        gross=consumption.get(q,0.)
        net=gross*settings['domestic']
        nominal=float(equity[q,'base']['end_ai_basket_bn'])-float(equity[q,'W']['end_ai_basket_bn']) if q in consumption else 0.
        real=nominal/float(wealth[q,'base']['pce_price'])
        for k,want in [('wealth_gap_nominal_bn',nominal),('wealth_gap_real_bn',real),
                       ('wealth_full_pce_loss_saar_bn',real*settings['mpc']),
                       ('wealth_real_pce_loss_saar_bn',gross),('wealth_domestic_pce_loss_saar_bn',net),
                       ('wealth_pce_import_saving_saar_bn',gross-net),
                       ('wealth_real_pce_loss_this_quarter_bn',gross/4)]:
            verify(row[k],want,(q,k))
    iq=rows(data/'ai_investment_shock_mechanism_quarterly.csv')
    for row in iq:
        t=row['quarter']
        g=invest[t,'B']; i=invest[t,'I']
        gl=float(g['ai_real_bn'])-float(i['ai_real_bn'])
        il=float(g['ai_import_bn'])-float(i['ai_import_bn'])
        for col,want in [('ai_investment_loss_saar_bn',gl),('ai_import_saving_saar_bn',il),
                         ('ai_domestic_loss_saar_bn',gl-il)]:
            verify(row[col],want,(t,col))
    assert len(iq)==13
    for row in rows(data/'ai_investment_mechanism_annual.csv'):
        y=row['year']
        for k in ('ai_investment_loss','ai_import_saving','ai_domestic_loss'):
            verify(row[f'{k}_bn'],mean(float(r[f'{k}_saar_bn']) for r in iq if r['quarter'].startswith(y)),(y,k))
        verify(row['gdp_level_loss_bn'],-float(macro[y,'I']['gdp_level_diff_bn']),(y,'I GDP level'))
        verify(row['gdp_growth_loss_pp'],-float(macro[y,'I']['gdp_growth_diff_pp']),(y,'I GDP growth'))
    for row in rows(data/'ai_wealth_mechanism_annual.csv'):
        y=row['year']
        amount=mean(v for q,v in consumption.items() if q.startswith(y))
        verify(row['wealth_real_pce_loss_bn'],amount,(y,'W lagged flow'))
        verify(row['wealth_domestic_pce_loss_bn'],amount*settings['domestic'],(y,'W domestic flow'))
        verify(row['gdp_level_loss_bn'],-float(macro[y,'W']['gdp_level_diff_bn']),(y,'W GDP level'))
        verify(row['gdp_growth_loss_pp'],-float(macro[y,'W']['gdp_growth_diff_pp']),(y,'W GDP growth'))
    for row in rows(data/'ai_investment_mechanism_quarterly.csv'):
        t=row['quarter']
        source=bridge[t,'base']
        for k in ('ai_investment_gross_pp','ai_import_pp','ai_direct_pp'):
            verify(row[k],source[k],(t,k))
    print('All six transmission output tables match independent source reconstruction.')
    return settings,consumption,macro,lost,freed


if __name__=='__main__':
    baseline_transmission(Path(sys.argv[1]))
