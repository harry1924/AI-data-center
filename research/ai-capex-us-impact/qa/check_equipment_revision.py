"""Check R2-01/R2-02 against the reviewer benchmarks and paired annual outputs."""
import csv
import math
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]

def read(name):
    with (root / 'data' / name).open(encoding='utf-8-sig') as stream:
        return list(csv.DictReader(stream))

expected = {
    'efficiency': [-44.8235294118, -55.2, -36.6379117029],
    'efficiency20': [-91.7142857143, -116.9142857143, -76.05],
}
def close(actual, target):
    assert math.isclose(actual, target, rel_tol=1e-9, abs_tol=1e-6), (actual, target)

rows = read('equipment_sensitivity.csv')
assert len(rows) == 24
annual = {(row['scenario'], row['policy'], row['year']): row for row in read('annual.csv')}
p = json.loads((root / 'data/parameters/core.json').read_text())
for row in rows:
    case, policy, year = (row[k] for k in ('case', 'policy', 'year'))
    f = lambda key: float(row[key])
    close(f('price_gap_nominal'), expected[case][int(year)-2027])
    close(f('investment') + f('price_gap_nominal'), f('target_nominal_investment_gap'))
    close(f('jobs_k'), f('first_round_jobs') + f('feedback_jobs_k'))
    close(f('feedback_jobs_k'), (f('gdp_gap')-f('first_round'))*4*p['employment_per_va']/4)
    if row['physical_equipment_unchanged'] == 'True':
        for key in ('physical_resource_va','first_round_labor','first_round_jobs','reallocation'):
            assert f(key) == 0, (case,policy,year,key,f(key))
        if policy == 'fixed':
            close(f('jobs_k'), 0)
    else:
        standard = annual[case, policy, year]
        for key in ('first_round_jobs','jobs_k','reallocation','investment','gdp_gap','price_gap_nominal'):
            close(f(key), float(standard[key]))
        close(f('physical_resource_va'), f('first_round'))
    print(case, policy, year, 'held='+row['physical_equipment_unchanged'],
          f"price={f('price_gap_nominal'):.6f} resource={f('physical_resource_va'):.6f} "
          f"reallocation={f('reallocation'):.6f} first_jobs={f('first_round_jobs'):.6f} "
          f"total_jobs={f('jobs_k'):.6f}")
for row in rows:
    if row['physical_equipment_unchanged'] == 'False':
        continue
    paired = next(candidate for candidate in rows if candidate['physical_equipment_unchanged']=='False'
                  and all(candidate[key]==row[key] for key in ('case','policy','year')))
    for key in ('first_round','investment','price_gap_nominal','target_nominal_investment_gap'):
        close(float(row[key]),float(paired[key]))
print('PASS: 24 rows, both policies; nominal bridge, physical resource channels and employment decomposition.')
