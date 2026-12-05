"""Rebuild the marked equity value counterfactual from underlying price growth."""
import sys
from pathlib import Path
from check_annual import read
from check_shocks import near, ix

rows = read(Path(sys.argv[1]))
market = ix(rows, 'quarter', 'scenario')
dates = sorted({r['quarter'] for r in rows})
previous = 0.
for i,q in enumerate(dates):
    b,w = [market[q, k] for k in ('base','W')]
    opening = float(b['open_ai_basket_bn'])
    rate = float(b['price_ai_return'])
    closing = opening*(1+rate)
    gap = -0.20 * closing
    actual_opening = opening+previous
    implied_return = (closing+gap)/actual_opening-1
    near(closing,float(b['end_ai_basket_bn']),(q,'baseline close'))
    near(actual_opening,float(w['open_ai_basket_bn']),(q,'shock open'))
    near(closing+gap,float(w['end_ai_basket_bn']),(q,'shock close'))
    near(implied_return,float(w['price_ai_return']),(q,'observed return'))
    if i:
        near(implied_return,rate,(q,'subsequent return equality'))
    for column in ('gain_ai_bottom_bn','gain_ai_top_bn','gain_listed_bn'):
        near(gap-previous, float(w[column])-float(b[column]),(q,column))
    for column in ('open_other_us_bn','open_foreign_bn','price_other_us_return','price_foreign_return'):
        near(b[column],w[column],(q,column))
    previous = gap
print('12-quarter W equity market level path rebuilt: price 0.8× baseline, subsequent rates match; non-AI portfolios and re-mark accounting checked.')
if len(sys.argv) > 3:
    import json
    from math import fsum
    params = json.loads(Path(sys.argv[3]).read_text())['center']
    wealth = ix(read(Path(sys.argv[2])),'quarter','scenario')
    differential = []
    for i,q in enumerate(dates):
        b,w = [wealth[q,k] for k in ('base','W')]
        nominal_gap = float(market[q,'W']['end_ai_basket_bn']) - float(market[q,'base']['end_ai_basket_bn'])
        near(b['pce_price'],w['pce_price'],(q,'deflator equality'))
        real_gap = nominal_gap/float(b['pce_price'])
        differential.append(real_gap)
        consumption_gap = params['mpc'] * fsum(
            differential[-1-lag]*weight for lag,weight in enumerate(params['weights'])
            if i>=lag)
        for prefix in ('ai','all'):
            for suffix,expected in [('stock_real_bn',real_gap), ('saar_bn',consumption_gap),
                                    ('import_saar_bn',consumption_gap*(1-params['domestic']))]:
                name = f'wealth_{prefix}_{suffix}'
                near(float(w[name])-float(b[name]),expected,(q,name))
    print('12-quarter wealth state and lagged gross/imported consumption differences independently rebuilt.')
