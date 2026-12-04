"""Parallel generic FRB/US checks. Preserve the Fed package unchanged.

Run with PYTHONPATH=pyfrbus:<dependencies> python run_frbus.py after extracting
the official pyfrbus and data-only archives in this directory.
"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent / "pyfrbus"))
import numpy as np
import pandas as pd
from pyfrbus.frbus import Frbus
from pyfrbus.load_data import load_data

root = Path(__file__).resolve().parent
start, end = pd.Period('2027Q1', freq='Q'), pd.Period('2031Q4', freq='Q')
periods = pd.period_range(start, end)
data = load_data(root / 'data_only_package' / 'LONGBASE.TXT')
data.loc[start:end, 'dfpdbt'] = 0
data.loc[start:end, 'dfpsrp'] = 1
series = ['xgdp', 'ec', 'lep', 'lhp', 'lur', 'rff', 'wpsn', 'rbbbp', 'ebfi']
outputs = []
annual_outputs = []

for monetary in ['fixed', 'rule']:
    for shock in ['investment', 'financial', 'joint']:
        frbus = Frbus(root / 'pyfrbus' / 'models' / 'model.xml')
        exog = ['rff'] if monetary == 'fixed' else []
        if shock in {'investment', 'joint'}:
            exog += ['ebfi']
        if shock in {'financial', 'joint'}:
            exog += ['wpsn', 'rbbbp']
        frbus.exogenize(exog)
        base = frbus.init_trac(start, end, data.copy())
        base_solved = frbus.solve(start, end, base.copy())
        np.testing.assert_allclose(
            base_solved.loc[periods, series], base.loc[periods, series],
            rtol=1e-4, atol=0.002
        )
        inputs = base.copy()
        year_one = periods[:4]
        if shock in {'investment', 'joint'}:
            # A $100bn annual gap allocated evenly is $100bn SAAR each quarter.
            # GDP deflator translates from current 2027 to the model's reference year.
            inputs.loc[year_one, 'ebfi'] -= 100 / (base.loc[year_one, 'pgdp'] / 100)
        if shock in {'financial', 'joint'}:
            inputs.loc[periods, 'wpsn'] *= 1 - np.r_[
                np.repeat(.20, 4), np.linspace(.20, 0, 17)[1:]
            ]
            inputs.loc[year_one, 'rbbbp'] += .75
            inputs.loc[periods[4:8], 'rbbbp'] += .375
        sim = frbus.solve(start, end, inputs)
        compare = pd.concat({
            'base': base_solved.loc[periods, series],
            'scenario': sim.loc[periods, series],
            'delta': sim.loc[periods, series] - base_solved.loc[periods, series],
        }, axis=1)
        compare.columns = ['_'.join(column) for column in compare]
        compare['delta_xgdp_pct'] = compare['delta_xgdp'] / compare['base_xgdp'] * 100
        prior = pd.period_range(start - 1, end)
        baseline_q = base_solved.loc[prior, 'xgdp']
        scenario_q = sim.loc[prior, 'xgdp']
        compare['gap_xgdp_growth_q_saar_pp'] = 100 * (
            (scenario_q / scenario_q.shift())**4 - (baseline_q / baseline_q.shift())**4
        ).loc[periods]
        annual_periods = pd.period_range(start - 4, end)
        annual_columns = ['xgdp', 'ec', 'lep', 'rff']
        annual_b = base_solved.loc[annual_periods, annual_columns].groupby(annual_periods.year).mean()
        annual_s = sim.loc[annual_periods, annual_columns].groupby(annual_periods.year).mean()
        annual = pd.DataFrame({
            'year': annual_b.index,
            'gdp_level_gap_pct': 100 * (annual_s.xgdp / annual_b.xgdp - 1),
            'gdp_growth_gap_pp': 100 * (annual_s.xgdp.pct_change() - annual_b.xgdp.pct_change()),
            'gdp_level_gap_real_usd_bn': annual_s.xgdp - annual_b.xgdp,
            'pce_level_gap_real_usd_bn': annual_s.ec - annual_b.ec,
            'business_sector_employment_gap_millions': annual_s.lep - annual_b.lep,
            'fed_funds_gap_pp': annual_s.rff - annual_b.rff,
            'policy': monetary,
            'shock': shock,
        }).loc[2027:]
        annual_outputs.append(annual)
        compare['policy'] = monetary
        compare['shock'] = shock
        compare['period'] = periods.astype(str)
        outputs.append(compare)
        all_outputs = pd.concat(outputs, ignore_index=True)
        all_outputs.to_csv(root / 'frbus_check.csv', index=False)
        pd.concat(annual_outputs, ignore_index=True).to_csv(root / 'frbus_annual_check.csv', index=False)
        print(monetary, shock, compare['delta_xgdp_pct'].round(3).tolist()[:8], flush=True)
