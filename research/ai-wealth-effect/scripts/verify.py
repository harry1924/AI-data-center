"""Independent accounting identities and export smoke checks."""
from pathlib import Path
from zipfile import ZipFile
from math import isclose
import csv
import json

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/'data'

def read(path):
    with path.open(encoding='utf-8-sig',newline='') as stream:
        return list(csv.DictReader(stream))

def near(a,b,tol=1e-8):
    assert isclose(float(a),float(b),abs_tol=tol,rel_tol=0), (a,b)

p = json.loads((DATA/'parameters.json').read_text())
q = read(DATA/'quarterly.csv')
a = read(DATA/'annual.csv')
q_by = {r['quarter']:r for r in q}
assert [r['quarter'] for r in q] == [f'{y}Q{i}' for y in range(2022,2027) for i in range(1,5)]
assert len(a)==5
for row in q:
    v = lambda k: float(row[k])
    near(v('pce_ai_actual_q_bn')*4,v('pce_ai_saar_bn'))
    near(v('domestic_ai_actual_q_bn')*4,v('domestic_ai_saar_bn'))
    near(v('pce_ai_saar_bn')*p['center']['domestic'],v('domestic_ai_saar_bn'))
    near(v('domestic_ai_saar_bn')*100/v('gdp_saar_bn'),v('gdp_level_ai_pct'))
    near((v('gdp_qoq_ai_bottom_only_pp')+v('gdp_qoq_ai_top_only_pp'))/2,v('gdp_qoq_ai_pp'))
    if row['ai_direct_pp']:
        near(sum(v(k) for k in ('ai_direct_pp','gdp_qoq_ai_pp','non_ai_residual_pp')),v('gdp_growth_saar_pct'))
    else:
        assert row['quarter']=='2026Q4' and not row['non_ai_residual_pp']
    if row['quarter'][-1] == '4':
        year = next(x for x in a if x['year']==row['quarter'][:4])
        near(v('rolling4_ai_pp'),year['growth_ai_pp'])
        near(v('rolling4_ai_exact_pp'),year['growth_ai_exact_pp'])
    assert float(row['gdp_qoq_ai_low_pp']) <= v('gdp_qoq_ai_pp') <= float(row['gdp_qoq_ai_high_pp'])
bridge = read(DATA/'bridge.csv')
near(bridge[0]['q3_pp'],.1551426048,1e-10)
near(bridge[0]['annual_pp'],.1773256407,1e-10)
near(sum(float(r['delta_annual_pp']) for r in bridge)+float(bridge[0]['annual_pp']),bridge[-1]['annual_pp'])
near(bridge[-1]['q3_pp'],q_by['2026Q3']['gdp_qoq_ai_exact_pp'])
near(bridge[-1]['annual_pp'],a[-1]['growth_ai_exact_pp'])
equity = read(DATA/'equity_inputs.csv')
for row in equity:
    if row['balance_change_bn'] and row['implied_other_bn']:
        near(float(row['gain_official_bn'])+float(row['transaction_nsa_bn'])+float(row['implied_other_bn']),row['balance_change_bn'])
assert not equity[-2]['gain_official_bn'] and not equity[-1]['gain_official_bn']
assert len(read(DATA/'timing_profiles.csv'))==144
for row in read(DATA/'capex_reconnect.csv'):
    if row['scenario']=='std_recover':
        near(row['delta_growth_pp'],0.)
    near(float(row['updated_growth_pp'])-float(row['published_growth_pp']),row['delta_growth_pp'])
book = ROOT/'reports/AI股票财富效应_测算底稿.xlsx'
with ZipFile(book) as z:
    assert z.testzip() is None
    charts = [n for n in z.namelist() if n.startswith('xl/charts/chart')]
    assert len(charts)==9
    assert any(b'<c:barChart>' in z.read(n) and b'<c:lineChart>' in z.read(n) for n in charts)
workbook = load_workbook(book, read_only=True, data_only=True)
assert len(workbook.sheetnames)>=9
assert (ROOT/'reports/AI股票财富效应_图集.html').stat().st_size>10000
print(f'{len(q)} quarters, {len(a)} annual periods and {len(equity)} equity rows checked.')
print('GDP decompositions, legacy anchors, bridge, imports, annual/rolling four-quarter identities, CAPEX pure-investment controls and workbook/HTML structure passed.')
