"""Integrity checks for old-study anchors and freeze clock."""
from pathlib import Path
import csv
import json
import math
from datetime import datetime
import sys
location=Path(sys.argv[1])
WEALTH=location.parent/'ai-wealth-effect'
def records(path):
    return list(csv.DictReader(path.open(encoding='utf-8-sig')))
r=next(a for a in records(WEALTH/'data/quarterly.csv') if a['quarter']=='2026Q3')
print('Wealth reference 2026Q3:', {k:float(r[k]) for k in ['gdp_saar_bn','stock_ai_real_bn','stock_all_real_bn','pce_ai_saar_bn','pce_all_saar_bn']})
p=json.loads((WEALTH/'data/parameters.json').read_text())['center']
assert abs(sum(p['weights'])-1)<1e-12
assert p['mpc']==.015 and p['domestic']==.87 and p['permanence']==.75 and p['decay']==.65
assert p['weights']==[.08,.13,.18,.22,.22,.17]
for code,end_date in [('PAYEMS','2026-11-01'),('UNRATE','2026-11-01'),
                      ('DPCERA3M086SBEA','2026-10-01'),('INDPRO','2026-10-01')]:
    path=location/'data/nowcast_raw'/f'{code}.csv'
    if not path.exists():
        continue
    latest=max(r['observation_date'] for r in records(path) if list(r.values())[1] not in ('','.','NA'))
    print(code,latest)
    assert latest==end_date
nipa=location/'data/raw/nipa_through_2026q3.csv'
if nipa.is_file():
    rows=records(nipa)
    components=['goods','services','residential','equipment','structures','ipp','inventory','government','exports','imports']
    errors=[]
    for item in rows:
        GDP=float(item['gdp_nominal_bn'])
        total=sum(((-1)**(k=='imports'))*float(item[k+'_nominal_bn']) for k in components)
        errors.append(abs(total-GDP))
    end=rows[-1]
    assert end['quarter']=='2026Q3'
    assert math.isclose(float(end['gdp_level_bn']),24665.201,abs_tol=1e-7)
    assert max(errors)<.005
    print('NIPA monthly-release vintage has',len(rows),'quarters; maximum nominal identity rounding gap',max(errors),'USD bn SAAR')
    print('2026Q3 component contribution sum:',sum(float(end[k+'_pp']) for k in components))
