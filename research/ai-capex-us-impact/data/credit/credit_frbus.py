"""Run official FRB/US model with an isolated BBB risk/term premium wedge.

To rerun, unpack ../evidence/pyfrbus.zip and ../evidence/data_only_package.zip
into one directory. Pass that directory to this script. Install the release's
dependencies as discussed in ../evidence/EVIDENCE_README.md.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
PACKAGES = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(PACKAGES / 'pyfrbus'))

import numpy as np
import pandas as pd
from pyfrbus.frbus import Frbus
from pyfrbus.load_data import load_data

start, end = pd.Period('2027Q1', freq='Q'), pd.Period('2031Q4', freq='Q')
periods = pd.period_range(start - 4, end)
base_file = PACKAGES / 'data_only_package' / 'LONGBASE.TXT'
data = load_data(base_file)
data.loc[start:end, 'dfpdbt'] = 0
data.loc[start:end, 'dfpsrp'] = 1
out = []
for monetary in ['fixed', 'rule']:
    model = Frbus(PACKAGES / 'pyfrbus' / 'models' / 'model.xml')
    controls = ['rbbbp', 'wpsn', 'phouse', 'rg10', 'rme', 'fpx']
    model.exogenize(controls + (['rff'] if monetary == 'fixed' else []))
    base_control = model.init_trac(start, end, data.copy())
    base = model.solve(start, end, base_control.copy())
    np.testing.assert_allclose(
        base.loc[start:end, 'xgdp'], data.loc[start:end, 'xgdp'], rtol=1e-4
    )
    for label, last_quarter in [('four_quarters', start + 3), ('step', end)]:
        shocked = base_control.copy()
        shocked.loc[start:last_quarter, 'rbbbp'] += 1
        scenario = model.solve(start, end, shocked)
        b = base.loc[periods, ['xgdp', 'ebfi', 'ec', 'rff']].groupby(periods.year).mean()
        s = scenario.loc[periods, ['xgdp', 'ebfi', 'ec', 'rff']].groupby(periods.year).mean()
        annual = pd.DataFrame(
            dict(year=b.index, policy=monetary, spread_path=label,
                 real_GDP_level_gap_pct=100 * (s.xgdp / b.xgdp - 1),
                 real_GDP_annual_growth_gap_pp=100 * (s.xgdp.pct_change() - b.xgdp.pct_change()),
                 real_BFI_level_gap_pct=100 * (s.ebfi / b.ebfi - 1),
                 real_PCE_level_gap_pct=100 * (s.ec / b.ec - 1),
                 ff_rate_gap_pp=s.rff - b.rff)
        ).loc[2027:]
        out.append(annual)
        print(annual.to_string(index=False), flush=True)
pd.concat(out, ignore_index=True).to_csv(ROOT / 'credit_frbus_external_check.csv', index=False)
